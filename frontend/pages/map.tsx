import maplibregl, { type GeoJSONSource, type GeoJSONSourceSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import {
  type Coordinates,
  DEFAULT_LOCATION,
  type ListItem,
  locateStores,
  type NearbyStore,
  type SavedLocation,
  type StoreResult,
  type Travel,
  type TravelMode,
  travelTimes,
} from "../lib/api";
import { arrangeStores, type CompareFilters, type CompareState } from "../lib/comparison";
import type { StoreChecks } from "../lib/storeChecks";
import { money, timeAgo } from "../lib/utils";

type PlacesState =
  | { status: "idle" }
  | { status: "loading"; places?: Map<string, NearbyStore | null> }
  | { status: "done"; places: Map<string, NearbyStore | null> }
  | { status: "error"; error: string };

type GeoJSONSourceData = Extract<GeoJSONSourceSpecification["data"], { type: "FeatureCollection" }>;

type Located = { store: StoreResult; place: NearbyStore };

// Free vector map tiles built from OpenStreetMap (no key needed).
const MAP_STYLE = "https://tiles.openfreemap.org/styles/liberty";

const LIVE_COLOR = "#2f7d4f";

const MODES: { value: TravelMode; label: string; words: string }[] = [
  { value: "DRIVE", label: "Drive", words: "drive" },
  { value: "WALK", label: "Walk", words: "walk" },
  { value: "TRANSIT", label: "Transit", words: "by transit" },
];

type Props = {
  location: SavedLocation;
  items: ListItem[];
  // The same comparison and filters as the compare page, so both show the same stores.
  comparison: CompareState;
  filters: CompareFilters;
  // Website checks of the stores (live price and stock from each store's own site).
  storeChecks: StoreChecks;
};

export default function MapPage(props: Props) {
  if (props.items.length === 0) {
    return (
      <div className="empty">
        <p>Your grocery list is empty. Add a few products first, then the stores that carry them show up here.</p>
        <a className="primary" href="#/list">← Build your list</a>
      </div>
    );
  }
  return <StoreMap {...props} />;
}

function StoreMap({ location, comparison, filters, storeChecks }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [origin, setOrigin] = useState<Coordinates | null>(null);
  const [mode, setMode] = useState<TravelMode>("DRIVE");
  const [placesState, setPlacesState] = useState<PlacesState>({ status: "idle" });
  const [travel, setTravel] = useState<{ key: string; times: Map<string, Travel | null> } | null>(null);
  const [travelError, setTravelError] = useState<string | null>(null);
  const [activeName, setActiveName] = useState<string | null>(null);

  // Exactly the stores the compare page shows, in the order it shows them.
  const data = "data" in comparison ? comparison.data : undefined;
  const { fullStores, partialStores, badgesFor } = arrangeStores(data?.stores ?? [], filters);
  const stores = [...fullStores, ...partialStores];
  const center = centerOf(location);
  const places = "places" in placesState ? placesState.places : undefined;
  const located: Located[] = stores.flatMap((store) => {
    const place = places?.get(store.name);
    return place ? [{ store, place }] : [];
  });

  // Create the map once.
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: MAP_STYLE,
      center: [center.lng, center.lat],
      zoom: 13,
    });
    mapRef.current = map;
    let unmounted = false;

    map.on("load", () => {
      map.addSource("stores", { type: "geojson", data: toGeoJson([]) });
      map.addLayer({
        id: "stores",
        type: "circle",
        source: "stores",
        paint: {
          "circle-radius": 7,
          // Green: prices and stock read from the store's own website. Teal: Google Shopping only.
          "circle-color": ["case", ["get", "live"], LIVE_COLOR, "#468189"],
          "circle-stroke-width": 2,
          "circle-stroke-color": "#fbf6e8",
        },
      });
      map.addLayer({
        id: "stores-active",
        type: "circle",
        source: "stores",
        filter: ["==", ["get", "name"], ""],
        paint: { "circle-radius": 10, "circle-color": "#031926", "circle-stroke-width": 3, "circle-stroke-color": "#fbf6e8" },
      });

      // Hovering a dot shows the store's name and highlights its card
      const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
      map.on("mouseenter", "stores", (event) => {
        const feature = event.features?.[0];
        if (!feature || feature.geometry.type !== "Point") return;
        map.getCanvas().style.cursor = "pointer";
        popup
          .setLngLat(feature.geometry.coordinates as [number, number])
          .setText(feature.properties.name)
          .addTo(map);
        setActiveName(feature.properties.name);
      });
      map.on("mouseleave", "stores", () => {
        map.getCanvas().style.cursor = "";
        popup.remove();
        setActiveName(null);
      });
      map.on("click", "stores", (event) => {
        const name = event.features?.[0]?.properties.name;
        if (name) document.getElementById(cardId(name))?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });

      setMapReady(true);

      // The user's position is only used for travel times; the view frames the stores.
      navigator.geolocation.getCurrentPosition(
        (position) => {
          if (unmounted) return;
          const here = { lat: position.coords.latitude, lng: position.coords.longitude };
          new maplibregl.Marker({ color: "#031926" }).setLngLat(here).addTo(map);
          setOrigin(here);
        },
        () => {},
        { timeout: 10000 },
      );
    });

    return () => {
      unmounted = true;
      map.remove();
      mapRef.current = null;
    };
    // The map is created once; location changes are handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Picking a new city in the header moves the map there until its stores load.
  const shownLocation = useRef(location.canonicalName);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || shownLocation.current === location.canonicalName) return;
    shownLocation.current = location.canonicalName;
    map.jumpTo({ center: [center.lng, center.lat], zoom: 13 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.canonicalName]);

  // Find the compared stores' branches whenever the compared stores change.
  const lookupKey = JSON.stringify([center, stores.map((store) => [store.name, store.address])]);
  useEffect(() => {
    if (stores.length === 0) {
      setPlacesState({ status: "idle" });
      return;
    }
    const controller = new AbortController();
    setPlacesState((previous) => ({ status: "loading", places: "places" in previous ? previous.places : undefined }));
    locateStores(stores, center, controller.signal)
      .then((results) =>
        setPlacesState({ status: "done", places: new Map(results.map((result) => [result.storeName, result.place])) }),
      )
      .catch((error: Error) => {
        if (!controller.signal.aborted) setPlacesState({ status: "error", error: error.message });
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lookupKey]);

  // Travel times from the user's position, for the chosen way of getting there.
  const travelKey = JSON.stringify([origin, mode, located.map(({ place }) => place.id)]);
  useEffect(() => {
    setTravelError(null);
    if (!origin || located.length === 0) return;
    const controller = new AbortController();
    travelTimes(origin, located.map(({ place }) => ({ lat: place.lat, lng: place.lng })), mode, controller.signal)
      .then((times) =>
        setTravel({ key: travelKey, times: new Map(located.map(({ place }, index) => [place.id, times[index]])) }),
      )
      .catch((error: Error) => {
        if (!controller.signal.aborted) setTravelError(error.message);
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [travelKey]);
  const times = travel?.key === travelKey ? travel.times : undefined;

  // Put the stores on the map and frame them.
  const markersKey = JSON.stringify(located.map(({ store, place }) => [store.name, place.id, Boolean(store.websiteCheck)]));
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    (map.getSource("stores") as GeoJSONSource | undefined)?.setData(toGeoJson(located));
    if (located.length === 0) return;
    const bounds = new maplibregl.LngLatBounds();
    for (const { place } of located) bounds.extend([place.lng, place.lat]);
    map.fitBounds(bounds, { padding: 60, maxZoom: 15, duration: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [markersKey, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (mapReady && map?.getLayer("stores-active")) map.setFilter("stores-active", ["==", ["get", "name"], activeName ?? ""]);
  }, [activeName, mapReady]);

  function showOnMap(place: NearbyStore) {
    mapRef.current?.flyTo({ center: [place.lng, place.lat], zoom: 16 });
  }

  const words = MODES.find((option) => option.value === mode)!.words;
  const loadingPlaces = placesState.status === "loading" || (placesState.status === "idle" && stores.length > 0);

  let status = "";
  if (!data && comparison.status !== "error") {
    status = `Checking prices near ${location.label}…`;
  } else if (data && loadingPlaces) {
    status = "Finding your compared stores on the map…";
  } else if (placesState.status === "done") {
    status =
      located.length === stores.length
        ? `${stores.length} ${stores.length === 1 ? "store" : "stores"} from your comparison.`
        : `${located.length} of ${stores.length} stores from your comparison are on the map.`;
    if (!origin) status += " Allow location access to see travel times.";
  }

  return (
    <div className="map-layout">
      <section className="map-sidebar" aria-label="Stores from your comparison">
        <fieldset>
          <legend>How are you getting there?</legend>
          <div className="segments">
            {MODES.map((option) => (
              <label key={option.value}>
                <input
                  type="radio"
                  name="mode"
                  value={option.value}
                  checked={mode === option.value}
                  onChange={() => setMode(option.value)}
                />
                <span>{option.label}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {comparison.status === "error" && (
          <div className="notice error">
            <p>{comparison.error}</p>
            <a href="#/compare">Try again on Compare stores</a>
          </div>
        )}
        {placesState.status === "error" && (
          <div className="notice error">
            <p>{placesState.error}</p>
          </div>
        )}
        {travelError && (
          <div className="notice error">
            <p>{travelError}</p>
          </div>
        )}
        {status && <p className="map-status">{status}</p>}
        {located.length > 0 && (
          <p className="map-legend">
            <span className="legend-dot live" /> Live prices from the store's website
            <span className="legend-dot" /> Google Shopping prices
          </p>
        )}

        {data && stores.length === 0 && (
          <p className="map-status">
            {data.stores.length === 0
              ? "No nearby stores carry anything on your list, so there's nothing to show yet."
              : "No stores match your compare filters."}{" "}
            <a href="#/compare">Go to Compare stores</a>
          </p>
        )}

        <ul className={`nearby-list${loadingPlaces || comparison.status === "loading" ? " is-stale" : ""}`}>
          {stores.map((store) => {
            const place = places?.get(store.name) ?? null;
            const time = place ? times?.get(place.id) : undefined;
            const hours = place ? todaysHours(place.hours) : "";
            return (
              <li
                key={store.name}
                id={cardId(store.name)}
                className={`store-card nearby-card${store.name === activeName ? " is-active" : ""}`}
                onMouseEnter={() => place && setActiveName(store.name)}
                onMouseLeave={() => setActiveName(null)}
              >
                <h3>
                  {place ? (
                    <button type="button" className="store-name" onClick={() => showOnMap(place)}>
                      {store.name}
                    </button>
                  ) : (
                    <span>{store.name}</span>
                  )}
                  <span className="tags">
                    {badgesFor(store).map((badge) => (
                      <span key={badge} className="best">{badge}</span>
                    ))}
                    {place?.openNow === true && <span className="best">Open now</span>}
                    {place?.openNow === false && <span className="closed-tag">Closed</span>}
                  </span>
                </h3>
                <p>
                  {store.itemsFound === store.itemsTotal
                    ? `Whole list · ${money(store.total)}`
                    : `${store.itemsFound} of ${store.itemsTotal} items · ${money(store.total)}`}
                </p>
                <LiveStatus store={store} check={storeChecks.checks[store.name]} />
                {place ? (
                  <>
                    {place.address && <p className="address">{place.address}</p>}
                    {(hours || place.phone) && (
                      <p className="address">
                        {hours}
                        {place.phone && (
                          <>
                            {hours && " · "}
                            <a href={`tel:${place.phone}`}>{place.phone}</a>
                          </>
                        )}
                      </p>
                    )}
                    {time && (
                      <p className="travel">
                        {Math.max(1, Math.round(time.seconds / 60))} min {words} · {(time.meters / 1609.34).toFixed(1)} mi
                      </p>
                    )}
                  </>
                ) : (
                  placesState.status === "done" && (
                    <p className="address">
                      {store.address ? `${store.address} · ` : ""}Not found on Google Maps, so it isn't on the map.
                    </p>
                  )
                )}
              </li>
            );
          })}
        </ul>
      </section>

      <div className="map-frame">
        <div ref={container} className="map-canvas" />
      </div>
    </div>
  );
}

/** Where this store's prices come from: its own website (checked by the AI agent) or Google Shopping. */
function LiveStatus({ store, check }: { store: StoreResult; check: StoreChecks["checks"][string] | undefined }) {
  if (check?.status === "starting" || check?.status === "running") {
    const site = check.status === "running" && check.site ? check.site : "the store's website";
    return <p className="live-status checking">Checking {site} for live prices and stock…</p>;
  }
  if (!store.websiteCheck) return null;
  const outOfStock = store.websiteCheck.outOfStock.length;
  return (
    <p className="live-status">
      ✓ Live from {store.websiteCheck.site} · {timeAgo(store.websiteCheck.checkedAt)}
      {outOfStock > 0 && ` · ${outOfStock} out of stock`}
    </p>
  );
}

function centerOf(location: SavedLocation): Coordinates {
  return { lat: location.lat ?? DEFAULT_LOCATION.lat!, lng: location.lng ?? DEFAULT_LOCATION.lng! };
}

function toGeoJson(located: Located[]): GeoJSONSourceData {
  return {
    type: "FeatureCollection",
    features: located.map(({ store, place }) => ({
      type: "Feature",
      properties: { name: store.name, live: Boolean(store.websiteCheck) },
      geometry: { type: "Point", coordinates: [place.lng, place.lat] },
    })),
  };
}

function todaysHours(hours: string[]) {
  // Google lists hours Monday first; getDay() counts from Sunday.
  const today = hours[(new Date().getDay() + 6) % 7];
  return today ? `Today ${today.replace(/^[^:]+:\s*/, "")}` : "";
}

function cardId(name: string) {
  return `map-store-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
}
