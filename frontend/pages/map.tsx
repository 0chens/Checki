import maplibregl, { type GeoJSONSource, type GeoJSONSourceSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import {
  type Coordinates,
  DEFAULT_LOCATION,
  findStores,
  type NearbyStore,
  type SavedLocation,
  type StoreArea,
  type TravelMode,
} from "../lib/api";

type StoresState =
  | { status: "idle" }
  | { status: "loading"; data?: NearbyStore[] }
  | { status: "done"; data: NearbyStore[] }
  | { status: "error"; error: string; data?: NearbyStore[] };

type GeoJSONSourceData = Extract<GeoJSONSourceSpecification["data"], { type: "FeatureCollection" }>;

// Free vector map tiles built from OpenStreetMap (no key needed).
const MAP_STYLE = "https://tiles.openfreemap.org/styles/liberty";

const MODES: { value: TravelMode; label: string; words: string }[] = [
  { value: "DRIVE", label: "Drive", words: "drive" },
  { value: "WALK", label: "Walk", words: "walk" },
  { value: "TRANSIT", label: "Transit", words: "by transit" },
];

type Props = {
  location: SavedLocation;
};

export default function MapPage({ location }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [area, setArea] = useState<StoreArea | null>(null);
  const [origin, setOrigin] = useState<Coordinates | null>(null);
  const [mode, setMode] = useState<TravelMode>("DRIVE");
  const [state, setState] = useState<StoresState>({ status: "idle" });
  const [moved, setMoved] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);

  function searchVisibleArea(map: maplibregl.Map) {
    setMoved(false);
    setArea(areaOf(map));
  }

  // Create the map once. Searching starts after we know where the user is (or that we can't).
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: MAP_STYLE,
      center: centerOf(location),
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
        paint: { "circle-radius": 7, "circle-color": "#468189", "circle-stroke-width": 2, "circle-stroke-color": "#fbf6e8" },
      });
      map.addLayer({
        id: "stores-active",
        type: "circle",
        source: "stores",
        filter: ["==", ["get", "id"], ""],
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
        setActiveId(feature.properties.id);
      });
      map.on("mouseleave", "stores", () => {
        map.getCanvas().style.cursor = "";
        popup.remove();
        setActiveId(null);
      });
      map.on("click", "stores", (event) => {
        const id = event.features?.[0]?.properties.id;
        if (id) document.getElementById(cardId(id))?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });

      navigator.geolocation.getCurrentPosition(
        (position) => {
          if (unmounted) return;
          const here = { lat: position.coords.latitude, lng: position.coords.longitude };
          new maplibregl.Marker({ color: "#031926" }).setLngLat(here).addTo(map);
          map.jumpTo({ center: here, zoom: 14 });
          setOrigin(here);
          searchVisibleArea(map);
        },
        () => {
          if (!unmounted) searchVisibleArea(map);
        },
        { timeout: 10000 },
      );
    });

    // Only the user's own drags and zooms carry an originalEvent; moves made in code don't.
    map.on("moveend", (event) => {
      if (event.originalEvent) setMoved(true);
    });

    return () => {
      unmounted = true;
      map.remove();
      mapRef.current = null;
    };
    // The map is created once; location changes are handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Picking a new city in the header moves the map there.
  const shownLocation = useRef(location.canonicalName);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || shownLocation.current === location.canonicalName) return;
    shownLocation.current = location.canonicalName;
    map.jumpTo({ center: centerOf(location), zoom: 13 });
    searchVisibleArea(map);
  }, [location]);

  useEffect(() => {
    if (!area) return;
    const controller = new AbortController();
    setState((previous) => ({ status: "loading", data: "data" in previous ? previous.data : undefined }));
    findStores(area, mode, origin, controller.signal)
      .then((data) => setState({ status: "done", data }))
      .catch((error: Error) => {
        if (!controller.signal.aborted) {
          setState((previous) => ({
            status: "error",
            error: error.message,
            data: "data" in previous ? previous.data : undefined,
          }));
        }
      });
    return () => controller.abort();
  }, [area, mode, origin]);

  const stores = ("data" in state && state.data) || [];

  useEffect(() => {
    (mapRef.current?.getSource("stores") as GeoJSONSource | undefined)?.setData(toGeoJson(stores));
  }, [stores]);

  useEffect(() => {
    const map = mapRef.current;
    if (map?.getLayer("stores-active")) map.setFilter("stores-active", ["==", ["get", "id"], activeId ?? ""]);
  }, [activeId]);

  function showOnMap(store: NearbyStore) {
    mapRef.current?.flyTo({ center: [store.lng, store.lat], zoom: 16 });
  }

  let status = "Finding your location…";
  if (state.status === "loading") status = "Finding grocery stores…";
  if (state.status === "done") {
    status = stores.length ? `${stores.length} grocery stores in this area.` : "No grocery stores found here.";
    if (stores.length && !origin) status += " Allow location access to see travel times.";
  }

  const words = MODES.find((option) => option.value === mode)!.words;

  return (
    <div className="map-layout">
      <section className="map-sidebar" aria-label="Nearby grocery stores">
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

        {state.status === "error" ? (
          <div className="notice error">
            <p>{state.error}</p>
          </div>
        ) : (
          <p className="map-status">{status}</p>
        )}

        <ul className={`nearby-list${state.status === "loading" ? " is-stale" : ""}`}>
          {stores.map((store) => (
            <li
              key={store.id}
              id={cardId(store.id)}
              className={`store-card nearby-card${store.id === activeId ? " is-active" : ""}`}
              onMouseEnter={() => setActiveId(store.id)}
              onMouseLeave={() => setActiveId(null)}
            >
              <h3>
                <button type="button" className="store-name" onClick={() => showOnMap(store)}>
                  {store.name}
                </button>
                {store.openNow === true && <span className="best">Open now</span>}
                {store.openNow === false && <span className="closed-tag">Closed</span>}
              </h3>
              {store.address && <p className="address">{store.address}</p>}
              <p className="address">
                {todaysHours(store.hours)}
                {store.phone && (
                  <>
                    {todaysHours(store.hours) && " · "}
                    <a href={`tel:${store.phone}`}>{store.phone}</a>
                  </>
                )}
              </p>
              {store.travel && (
                <p className="travel">
                  {Math.max(1, Math.round(store.travel.seconds / 60))} min {words} ·{" "}
                  {(store.travel.meters / 1609.34).toFixed(1)} mi
                </p>
              )}
            </li>
          ))}
        </ul>
      </section>

      <div className="map-frame">
        <div ref={container} className="map-canvas" />
        {moved && area && (
          <button type="button" className="primary search-here" onClick={() => mapRef.current && searchVisibleArea(mapRef.current)}>
            Search this area
          </button>
        )}
      </div>
    </div>
  );
}

function centerOf(location: SavedLocation): [number, number] {
  return [location.lng ?? DEFAULT_LOCATION.lng!, location.lat ?? DEFAULT_LOCATION.lat!];
}

/** The circle that covers what's on screen, capped at Google's 50 km limit. */
function areaOf(map: maplibregl.Map): StoreArea {
  const center = map.getCenter();
  const radius = Math.round(center.distanceTo(map.getBounds().getNorthEast()));
  return { lat: center.lat, lng: center.lng, radius: Math.min(50000, Math.max(100, radius)) };
}

function toGeoJson(stores: NearbyStore[]): GeoJSONSourceData {
  return {
    type: "FeatureCollection",
    features: stores.map((store) => ({
      type: "Feature",
      properties: { id: store.id, name: store.name },
      geometry: { type: "Point", coordinates: [store.lng, store.lat] },
    })),
  };
}

function todaysHours(hours: string[]) {
  // Google lists hours Monday first; getDay() counts from Sunday.
  const today = hours[(new Date().getDay() + 6) % 7];
  return today ? `Today ${today.replace(/^[^:]+:\s*/, "")}` : "";
}

function cardId(id: string) {
  return `store-${id}`;
}
