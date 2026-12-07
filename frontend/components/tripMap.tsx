// The trip plan's map: where you start, the numbered stops in visiting order, and the
// route through them (from /api/trip-route). Same free OpenFreeMap tiles as the store map.

import maplibregl, { type GeoJSONSource } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import type { Coordinates } from "../lib/api";

const MAP_STYLE = "https://tiles.openfreemap.org/styles/liberty";

export type MapStop = { name: string; lat: number; lng: number };

type Props = {
  origin: Coordinates | null;
  stops: MapStop[]; // in visiting order; marker n is stops[n - 1]
  path: [number, number][] | null; // [lng, lat] along the route
};

export default function TripMap({ origin, stops, path }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markers = useRef<maplibregl.Marker[]>([]);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const first = origin ?? stops[0];
    const map = new maplibregl.Map({
      container: container.current!,
      style: MAP_STYLE,
      center: first ? [first.lng, first.lat] : [-71.0589, 42.3601],
      zoom: 12,
      attributionControl: { compact: true },
    });
    mapRef.current = map;
    map.on("load", () => {
      map.addSource("route", { type: "geojson", data: line([]) });
      map.addLayer({
        id: "route-casing",
        type: "line",
        source: "route",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#fbf6e8", "line-width": 8 },
      });
      map.addLayer({
        id: "route",
        type: "line",
        source: "route",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#031926", "line-width": 4 },
      });
      // Start with the map credits folded into the (i) button so they don't cover a phone-sized map.
      container.current?.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show");
      setReady(true);
    });
    return () => {
      map.remove();
      mapRef.current = null;
    };
    // The map is created once; the effect below keeps it up to date.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const key = JSON.stringify([origin, stops, path?.length, path?.[0], path?.[path.length - 1]]);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;

    (map.getSource("route") as GeoJSONSource | undefined)?.setData(line(path ?? []));

    for (const marker of markers.current) marker.remove();
    markers.current = [];
    if (origin) {
      markers.current.push(
        new maplibregl.Marker({ element: pin("⌂", "trip-pin home", "Your starting point") })
          .setLngLat([origin.lng, origin.lat])
          .addTo(map),
      );
    }
    stops.forEach((stop, index) => {
      markers.current.push(
        new maplibregl.Marker({ element: pin(String(index + 1), "trip-pin", `Stop ${index + 1}: ${stop.name}`) })
          .setLngLat([stop.lng, stop.lat])
          .setPopup(new maplibregl.Popup({ offset: 16, closeButton: false }).setText(`${index + 1}. ${stop.name}`))
          .addTo(map),
      );
    });

    const bounds = new maplibregl.LngLatBounds();
    for (const point of path ?? []) bounds.extend(point);
    for (const point of [...(origin ? [origin] : []), ...stops]) bounds.extend([point.lng, point.lat]);
    if (!bounds.isEmpty()) map.fitBounds(bounds, { padding: 50, maxZoom: 15, duration: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ready]);

  return <div ref={container} className="trip-map" role="region" aria-label="Map of your trip" />;
}

function line(coordinates: [number, number][]) {
  return {
    type: "FeatureCollection" as const,
    features:
      coordinates.length > 1
        ? [{ type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates } }]
        : [],
  };
}

function pin(text: string, className: string, label: string) {
  const element = document.createElement("div");
  element.className = className;
  element.textContent = text;
  element.setAttribute("aria-label", label);
  element.title = label;
  return element;
}
