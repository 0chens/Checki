// The route for a trip plan: where the trip starts, where each stop is, and Google's
// round trip through them (/api/trip-route), for the trip plan's map and stop order.

import { useEffect, useState } from "react";
import { type Coordinates, locateStores, type TripRoute, type TripStop, tripRoute } from "./api";

export type RouteMode = "DRIVE" | "WALK";

export type StartPoint = { point: Coordinates; source: "here" | "search" };

type RouteState =
  | { status: "idle" }
  | { status: "loading"; key: string }
  | { status: "done"; key: string; route: TripRoute }
  | { status: "error"; key: string; error: string };

/** The user's position from the browser, else the location picked in the header (null while asking). */
export function useStartPoint(center: Coordinates): StartPoint | null {
  const [here, setHere] = useState<Coordinates | null | undefined>(undefined);
  useEffect(() => {
    if (!navigator.geolocation) {
      setHere(null);
      return;
    }
    let cancelled = false;
    navigator.geolocation.getCurrentPosition(
      (position) => !cancelled && setHere({ lat: position.coords.latitude, lng: position.coords.longitude }),
      () => !cancelled && setHere(null),
      { timeout: 8000, maximumAge: 5 * 60 * 1000 },
    );
    return () => {
      cancelled = true;
    };
  }, []);
  if (here === undefined) return null;
  return here ? { point: here, source: "here" } : { point: center, source: "search" };
}

/** Straight-line miles between two points. */
export function milesBetween(a: Coordinates, b: Coordinates) {
  const radians = (degrees: number) => (degrees * Math.PI) / 180;
  const dLat = radians(b.lat - a.lat);
  const dLng = radians(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(radians(a.lat)) * Math.cos(radians(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 3958.8 * 2 * Math.asin(Math.sqrt(h));
}

/** Each stop's position: the branch the comparison found, else a Google Places lookup (null if none). */
function useStopPositions(stops: TripStop[], center: Coordinates) {
  const [looked, setLooked] = useState<Map<string, Coordinates | null>>(new Map());
  const missing = stops.filter((stop) => (stop.lat === null || stop.lng === null) && !looked.has(stop.storeName));
  const missingKey = JSON.stringify(missing.map((stop) => [stop.storeName, stop.address]));

  useEffect(() => {
    if (missing.length === 0) return;
    const controller = new AbortController();
    locateStores(missing.map((stop) => ({ name: stop.storeName, address: stop.address })), center, controller.signal)
      .then((results) =>
        setLooked((previous) => {
          const next = new Map(previous);
          for (const result of results) {
            next.set(result.storeName, result.place ? { lat: result.place.lat, lng: result.place.lng } : null);
          }
          return next;
        }),
      )
      .catch(() => {
        if (controller.signal.aborted) return;
        setLooked((previous) => new Map([...previous, ...missing.map((stop) => [stop.storeName, null] as const)]));
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [missingKey]);

  const positions = new Map<string, Coordinates | null | undefined>();
  for (const stop of stops) {
    positions.set(
      stop.storeName,
      stop.lat !== null && stop.lng !== null ? { lat: stop.lat, lng: stop.lng } : looked.get(stop.storeName),
    );
  }
  return positions; // undefined = still looking it up
}

export type PlacedStop = { stop: TripStop; position: Coordinates };

/**
 * The trip's start, its stops in visiting order (Google's order once the route is in,
 * else the plan's), the route, and the stops that couldn't be put on the map.
 */
export function useTripRoute(stops: TripStop[], center: Coordinates, mode: RouteMode, start: StartPoint | null) {
  const positions = useStopPositions(stops, center);
  const placed: PlacedStop[] = stops.flatMap((stop) => {
    const position = positions.get(stop.storeName);
    return position ? [{ stop, position }] : [];
  });
  const unplaced = stops.filter((stop) => positions.get(stop.storeName) === null);
  const locating = stops.some((stop) => positions.get(stop.storeName) === undefined);

  const [state, setState] = useState<RouteState>({ status: "idle" });
  const key = JSON.stringify([start?.point, mode, placed.map(({ position }) => position)]);
  const ready = start !== null && !locating && placed.length > 0;

  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    setState({ status: "loading", key });
    tripRoute(start!.point, placed.map(({ position }) => position), mode, controller.signal)
      .then((route) => setState({ status: "done", key, route }))
      .catch((error: Error) => {
        if (!controller.signal.aborted) setState({ status: "error", key, error: error.message });
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ready]);

  const current = "key" in state && state.key === key ? state : null;
  const route = current?.status === "done" ? current.route : null;
  const ordered = route ? route.order.map((index) => placed[index]) : placed;
  return {
    start,
    ordered,
    unplaced,
    route,
    // Asking for the position, finding stops, or waiting for Google's route.
    loading: start === null || locating || (ready && (current === null || current.status === "loading")),
    error: current?.status === "error" ? current.error : null,
  };
}

/** A Google Maps link for the whole round trip, for turn-by-turn directions on a phone. */
export function googleMapsLink(start: Coordinates, stops: Coordinates[], mode: RouteMode) {
  const point = ({ lat, lng }: Coordinates) => `${lat},${lng}`;
  const params = new URLSearchParams({
    api: "1",
    origin: point(start),
    destination: point(start),
    travelmode: mode === "WALK" ? "walking" : "driving",
  });
  if (stops.length > 0) params.set("waypoints", stops.map(point).join("|"));
  return `https://www.google.com/maps/dir/?${params}`;
}
