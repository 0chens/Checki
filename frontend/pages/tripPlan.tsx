// Trip plan: split the list across a few of the compared stores for the lowest total
// (backend/app/services/trip_planner.py), map the round trip through them
// (lib/tripRoute.ts), then check items off while shopping.

import { lazy, Suspense, useEffect, useState } from "react";
import LocationNudge from "../components/locationNudge";
import { DEFAULT_LOCATION, type ListItem, planTrip, type SavedLocation, type Travel, type TripPlan, type TripStop } from "../lib/api";
import { arrangeStores, type CompareFilters, type CompareState, DISTANCE_CEILING } from "../lib/comparison";
import { isPreferredStore, mileCostFrom, usePreferences } from "../lib/preferences";
import { googleMapsLink, milesBetween, type RouteMode, useStartPoint, useTripRoute } from "../lib/tripRoute";
import { money, usePersistentState } from "../lib/utils";

// The map library is most of the app's code: load it only when a trip map is shown
// (base.tsx also fetches it in the background shortly after the app starts).
const TripMap = lazy(() => import("../components/tripMap"));

type PlanState =
  | { status: "idle" }
  | { status: "loading"; plan?: TripPlan }
  | { status: "done"; plan: TripPlan }
  | { status: "error"; error: string };

const STOP_OPTIONS = [1, 2, 3];

const ROUTE_MODES: { value: RouteMode; label: string; words: string }[] = [
  { value: "DRIVE", label: "Drive", words: "drive" },
  { value: "WALK", label: "Walk", words: "walk" },
];

// How much an extra mile of travel is worth avoiding, in dollars.
const MILE_OPTIONS = [
  { value: 0, label: "Cheapest" },
  { value: 0.5, label: "Balanced" },
  { value: 1.5, label: "Closest" },
];

type Props = {
  location: SavedLocation;
  onLocationChange: (location: SavedLocation) => void;
  items: ListItem[];
  // The compare page's comparison and filters: the plan uses the stores it shows within the distance limit.
  comparison: CompareState;
  filters: CompareFilters;
};

const miles = (meters: number) => `${(meters / 1609.34).toFixed(1)} mi`;
const minutes = (seconds: number) => {
  const total = Math.max(1, Math.round(seconds / 60));
  return total < 60 ? `${total} min` : `${Math.floor(total / 60)} hr ${total % 60} min`;
};
const legText = (leg: Travel, words: string) => `${minutes(leg.seconds)} ${words} · ${miles(leg.meters)}`;

export default function TripPage({ location, onLocationChange, items, comparison, filters }: Props) {
  const [maxStops, setMaxStops] = usePersistentState("checki.tripStops", 2);
  // Signed-in users start from their saved priority; "Only my stores" uses their favorite stores.
  const preferences = usePreferences();
  const [mileCost, setMileCost] = usePersistentState("checki.tripMileCost", mileCostFrom(preferences));
  const [onlyMine, setOnlyMine] = usePersistentState("checki.tripOnlyMine", false);
  const [checked, setChecked] = usePersistentState<string[]>("checki.tripChecked", []);
  const [mode, setMode] = usePersistentState<RouteMode>("checki.tripMode", "DRIVE");
  const [state, setState] = useState<PlanState>({ status: "idle" });

  const center = { lat: location.lat ?? DEFAULT_LOCATION.lat!, lng: location.lng ?? DEFAULT_LOCATION.lng! };
  // Where the trip starts: the browser's position if allowed, else the location in the header.
  const start = useStartPoint(center);

  const data = "data" in comparison ? comparison.data : undefined;
  // Budget and "whole list only" are about one store, so a split trip ignores them. The distance
  // limit still applies, measured from where the trip starts (below).
  const { visibleStores } = arrangeStores(data?.stores ?? [], {
    ...filters,
    maxPrice: null,
    fullListOnly: false,
    maxDistance: DISTANCE_CEILING,
  });
  const hasFavorites = (preferences?.preferredStores.length ?? 0) > 0;
  const mineOnly = onlyMine && hasFavorites;
  // Compare stores measures distance from the header's location; a trip is from where it starts.
  const stores = visibleStores
    .filter((store) => store.lines.length > 0 && (!mineOnly || isPreferredStore(preferences, store.name)))
    .map((store) =>
      start && store.lat !== null && store.lng !== null
        ? { ...store, distance: Math.round(milesBetween(start.point, { lat: store.lat, lng: store.lng }) * 10) / 10 }
        : store,
    )
    .filter(
      (store) => filters.maxDistance >= DISTANCE_CEILING || store.distance === null || store.distance <= filters.maxDistance,
    );

  const requestKey = JSON.stringify([
    maxStops,
    mileCost,
    items.map((item) => [item.id, item.quantity]),
    stores.map((store) => [store.name, store.distance, store.lines.map((line) => [line.itemId, line.price])]),
  ]);

  useEffect(() => {
    if (items.length === 0 || stores.length === 0) {
      setState({ status: "idle" });
      return;
    }
    const controller = new AbortController();
    setState((previous) => ({ status: "loading", plan: "plan" in previous ? previous.plan : undefined }));
    planTrip(stores, items, maxStops, mileCost, controller.signal)
      .then((plan) => setState({ status: "done", plan }))
      .catch((error: Error) => {
        if (!controller.signal.aborted) setState({ status: "error", error: error.message });
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey]);

  const plan = "plan" in state ? state.plan : undefined;
  const trip = useTripRoute(plan?.stops ?? [], center, mode, start);

  if (items.length === 0) {
    return (
      <div className="empty">
        <p>Your grocery list is empty. Add a few products first, then plan where to buy them.</p>
        <a className="primary" href="#/list">← Build your list</a>
      </div>
    );
  }

  // Straight-line miles from the trip's start, once the stop is on the map; else the
  // comparison's distance, which is measured from the header's location.
  function stopDistance(stop: TripStop) {
    const position = trip.ordered.find((placed) => placed.stop === stop)?.position;
    if (start && position) {
      const words = start.source === "here" ? "from you" : `from ${location.label}`;
      return `${milesBetween(start.point, position).toFixed(1)} mi ${words}`;
    }
    return stop.distance !== null ? `${stop.distance.toFixed(1)} mi from ${location.label}` : null;
  }
  const modeWords = ROUTE_MODES.find((option) => option.value === mode)!.words;
  const titles = new Map(items.map((item) => [item.id, item.title]));
  const planned = plan?.stops.flatMap((stop) => stop.items.map((line) => line.itemId)) ?? [];
  const checkedSet = new Set(checked);
  const doneCount = planned.filter((id) => checkedSet.has(id)).length;

  function toggle(itemId: string) {
    setChecked((previous) =>
      previous.includes(itemId) ? previous.filter((id) => id !== itemId) : [...previous, itemId],
    );
  }

  return (
    <div className="compare-layout">
      <form onSubmit={(event) => event.preventDefault()}>
        <fieldset className="priority">
          <legend>How many stores will you visit?</legend>
          <div className="segments">
            {STOP_OPTIONS.map((count) => (
              <label key={count}>
                <input
                  type="radio"
                  name="stops"
                  checked={maxStops === count}
                  onChange={() => setMaxStops(count)}
                />
                <span>{count === 1 ? "1 store" : `Up to ${count}`}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="priority">
          <legend>Lowest price or less driving?</legend>
          <div className="segments">
            {MILE_OPTIONS.map((option) => (
              <label key={option.value}>
                <input
                  type="radio"
                  name="mileCost"
                  checked={mileCost === option.value}
                  onChange={() => setMileCost(option.value)}
                />
                <span>{option.label}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <p className="fine-print">
          {mileCost === 0
            ? "Distance is ignored: the plan goes wherever prices are lowest."
            : `Each mile to a store counts as ${money(mileCost)}, so an extra stop has to save more than the drive costs.`}{" "}
          Stores farther than your distance limit on Compare stores are left out.
        </p>
        <fieldset className="priority" style={{ marginTop: 16 }}>
          <legend>How are you getting there?</legend>
          <div className="segments">
            {ROUTE_MODES.map((option) => (
              <label key={option.value}>
                <input
                  type="radio"
                  name="routeMode"
                  checked={mode === option.value}
                  onChange={() => setMode(option.value)}
                />
                <span>{option.label}</span>
              </label>
            ))}
          </div>
        </fieldset>
        {hasFavorites && (
          <label className="checkbox-row" style={{ marginTop: 16 }}>
            <input type="checkbox" checked={onlyMine} onChange={(event) => setOnlyMine(event.target.checked)} />
            Only my stores ({preferences!.preferredStores.join(", ")})
          </label>
        )}
      </form>

      <section aria-label="Your trip plan" className={state.status === "loading" ? "is-stale" : undefined}>
        <LocationNudge
          location={location}
          onChange={onLocationChange}
          here={start?.source === "here" ? start.point : null}
        />
        {comparison.status === "error" && (
          <div className="notice error">
            <p>{comparison.error}</p>
            <a href="#/compare">Try again on Compare stores</a>
          </div>
        )}
        {state.status === "error" && (
          <div className="notice error">
            <p>{state.error}</p>
          </div>
        )}
        {!data && comparison.status !== "error" && <p className="map-status">Checking prices at nearby stores…</p>}
        {data && stores.length === 0 && (
          <p className="map-status">
            {mineOnly
              ? "None of your stores within your distance limit sells anything on your list. Untick “Only my stores” to use every store."
              : "No compared store within your distance limit sells anything on your list."}{" "}
            <a href="#/compare">Go to Compare stores</a>
          </p>
        )}

        {plan && (
          <>
            <div className="notice trip-summary">
              <p>{plan.summary}</p>
            </div>

            <div className="trip-progress">
              <p>
                {doneCount === planned.length && planned.length > 0
                  ? "All done. Happy cooking!"
                  : `Checked off ${doneCount} of ${planned.length} items`}
              </p>
              {doneCount > 0 && (
                <button type="button" onClick={() => setChecked([])}>
                  Uncheck all
                </button>
              )}
            </div>

            <div className="trip-route">
              <Suspense fallback={<div className="trip-map" aria-hidden="true" />}>
                <TripMap
                  origin={trip.start?.point ?? null}
                  stops={trip.ordered.map(({ stop, position }) => ({ name: stop.storeName, ...position }))}
                  path={trip.route?.path ?? null}
                />
              </Suspense>
              <p className="map-status">
                {trip.error
                  ? `Couldn't get the route: ${trip.error}`
                  : trip.route && trip.start
                    ? `Round trip from ${trip.start.source === "here" ? "your location" : location.label}: ${miles(trip.route.meters)} · ${minutes(trip.route.seconds)} ${modeWords}.`
                    : trip.loading
                      ? trip.start === null
                        ? "Finding your location…"
                        : "Planning the route…"
                      : ""}{" "}
                {trip.route && trip.start && (
                  <a
                    href={googleMapsLink(trip.start.point, trip.ordered.map(({ position }) => position), mode)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open in Google Maps →
                  </a>
                )}
              </p>
              {trip.start?.source === "search" && (
                <p className="fine-print">
                  Starting from {location.label}. Allow location access to start from where you are.
                </p>
              )}
            </div>

            <ol className="trip-stops">
              {[...trip.ordered.map(({ stop }) => stop), ...plan.stops.filter((stop) => !trip.ordered.some((placed) => placed.stop === stop))].map((stop, index) => (
                <li key={stop.storeName} className="store-card">
                  <h3>
                    <span>
                      Stop {index + 1}: {stop.storeName}
                    </span>
                    <span className="tags">
                      {isPreferredStore(preferences, stop.storeName) && <span className="best">Your store</span>}
                      <span className="best">{money(stop.subtotal)}</span>
                    </span>
                  </h3>
                  {(stop.address || stop.distance !== null) && (
                    <p className="address">
                      {[stop.address, stopDistance(stop)].filter(Boolean).join(" · ")}
                    </p>
                  )}
                  {trip.route?.legs[index] && (
                    <p className="trip-leg">
                      {legText(trip.route.legs[index], modeWords)} from {index === 0 ? "your start" : `stop ${index}`}
                    </p>
                  )}
                  {trip.unplaced.includes(stop) && <p className="trip-leg">Not on the map: Google Maps couldn't find this branch.</p>}
                  <ul className="checklist">
                    {stop.items.map((line) => (
                      <li key={line.itemId} className={checkedSet.has(line.itemId) ? "is-done" : undefined}>
                        <label>
                          <input
                            type="checkbox"
                            checked={checkedSet.has(line.itemId)}
                            onChange={() => toggle(line.itemId)}
                          />
                          <span className="checklist-title">
                            {titles.get(line.itemId) ?? line.title}
                            {line.quantity > 1 && ` × ${line.quantity}`}
                          </span>
                          <span className="checklist-price">{money(line.lineTotal)}</span>
                        </label>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>

            {trip.route && trip.route.legs.length > trip.ordered.length && (
              <p className="trip-leg trip-home">
                Back to your start: {legText(trip.route.legs[trip.route.legs.length - 1], modeWords)}
              </p>
            )}

            {plan.missing.length > 0 && (
              <p className="missing">
                {mineOnly ? "Not sold at your stores" : "Not sold at any compared store"}: {plan.missing.map((id) => titles.get(id) ?? id).join(", ")}
              </p>
            )}
            {plan.singleStore && plan.stops.length > 1 && (
              <p className="fine-print">
                Best single store: {plan.singleStore.storeName}, {money(plan.singleStore.total)} for{" "}
                {plan.singleStore.itemsFound} of {plan.itemsTotal} items.
              </p>
            )}
            <p className="fine-print">
              Each item goes to the cheapest store in the plan that sells it. The plan weighs each store's distance
              from you; the route and its times come from Google Maps.
            </p>
          </>
        )}
      </section>
    </div>
  );
}
