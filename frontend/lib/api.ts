// Typed client for the Checki FastAPI backend (proxied at /api by Vite).

export type Offer = {
  title: string;
  store: string;
  price: number;
  priceText: string | null;
  unitPrice: string | null;
  link: string | null;
  thumbnail: string | null;
  nearby: boolean;
  distance: number | null;
  delivery: string | null;
};

export type Product = {
  id: string;
  title: string;
  thumbnail: string | null;
  minPrice: number;
  maxPrice: number;
  storeCount: number;
  nearby: boolean;
  rating: number | null;
  reviews: number | null;
  offers: Offer[];
};

export type SearchResponse = {
  query: string;
  location: string;
  fetchedAt: number;
  products: Product[];
};

export type Place = {
  name: string | null;
  canonicalName: string;
  countryCode: string | null;
  targetType: string | null;
  lat: number | null;
  lng: number | null;
};

export type SavedLocation = {
  canonicalName: string;
  label: string;
  lat: number | null;
  lng: number | null;
};

export const DEFAULT_LOCATION: SavedLocation = {
  canonicalName: "Boston,Massachusetts,United States",
  label: "Boston, Massachusetts",
  lat: 42.3600825,
  lng: -71.0588801,
};

export type ListItem = {
  id: string;
  title: string;
  query: string;
  thumbnail: string | null;
  price: number;
  quantity: number;
  anyBrand: boolean;
};

export type StoreLine = {
  itemId: string;
  title: string;
  quantity: number;
  price: number;
  lineTotal: number;
  match: "exact" | "similar";
  link: string | null;
  unitPrice: string | null;
  thumbnail: string | null;
};

/** A brick-and-mortar store (grocery, convenience, pharmacy, big-box). */
export type StoreResult = {
  name: string;
  total: number;
  distance: number | null;
  driveMinutes: number | null;
  distanceSource: "google_shopping" | "google_maps" | null;
  address: string | null;
  itemsFound: number;
  itemsTotal: number;
  missing: string[];
  lines: StoreLine[];
};

export type CompareResponse = {
  location: string;
  itemsTotal: number;
  fetchedAt: number;
  warnings: string[];
  stores: StoreResult[];
};

const UNREACHABLE =
  "Can't reach the Checki API. Start the backend (see backend/README.md) and try again.";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error(UNREACHABLE);
  }

  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()).detail;
    } catch {
      // The Vite proxy answers with an empty body when the backend is down.
    }
    if (typeof detail === "string") throw new Error(detail);
    if (Array.isArray(detail)) throw new Error("Please check your input and try again.");
    throw new Error(response.status >= 500 ? UNREACHABLE : `Request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

/** Products sold at physical stores near `location` (the server drops online-only sellers). */
export function searchProducts(query: string, location: SavedLocation, signal?: AbortSignal) {
  const params = new URLSearchParams({ q: query, location: location.canonicalName });
  if (location.lat != null && location.lng != null) {
    params.set("lat", String(location.lat));
    params.set("lng", String(location.lng));
  }
  return request<SearchResponse>(`/api/products/search?${params}`, { signal });
}

export function searchLocations(query: string, signal?: AbortSignal) {
  const params = new URLSearchParams({ q: query });
  return request<Place[]>(`/api/locations?${params}`, { signal });
}

export function compareList(location: SavedLocation, items: ListItem[], signal?: AbortSignal) {
  return request<CompareResponse>("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({
      location: location.canonicalName,
      lat: location.lat,
      lng: location.lng,
      items: items.map(({ id, query, title, quantity, price, anyBrand }) => ({
        id,
        query,
        title,
        quantity,
        price,
        anyBrand,
      })),
    }),
  });
}

/** One stop of a trip plan: the list items to buy at this store. */
export type TripStop = {
  storeName: string;
  address: string | null;
  distance: number | null;
  items: { itemId: string; title: string; quantity: number; price: number; lineTotal: number }[];
  subtotal: number;
};

/** The cheapest way to buy the list at up to `maxStops` stores (backend/app/services/trip_planner.py). */
export type TripPlan = {
  stops: TripStop[];
  total: number;
  miles: number | null;
  itemsFound: number;
  itemsTotal: number;
  missing: string[];
  savings: number | null;
  singleStore: { storeName: string; total: number; itemsFound: number } | null;
  maxStops: number;
  mileCost: number;
  summary: string;
};

export function planTrip(
  stores: StoreResult[],
  items: ListItem[],
  maxStops: number,
  mileCost: number,
  signal?: AbortSignal,
) {
  return request<TripPlan>("/api/trip-plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({
      items: items.map(({ id, title, quantity }) => ({ id, title, quantity })),
      stores: stores.map(({ name, address, distance, lines }) => ({
        name,
        address,
        distance,
        lines: lines.map(({ itemId, title, price }) => ({ itemId, title, price })),
      })),
      maxStops,
      mileCost,
    }),
  });
}

export type TravelMode = "DRIVE" | "WALK" | "TRANSIT";

export type Coordinates = { lat: number; lng: number };

export type Travel = { seconds: number; meters: number };

/** A store branch from Google Places, for the store map. */
export type NearbyStore = {
  id: string;
  name: string;
  address: string | null;
  lat: number;
  lng: number;
  phone: string | null;
  openNow: boolean | null;
  hours: string[]; // Monday first, e.g. "Monday: 7:00 AM – 10:00 PM"
  mapsUrl: string | null;
};

/** A compared store and its branch on the map (null when Google Places has none). */
export type LocatedStore = { storeName: string; place: NearbyStore | null };

/** Find the compare page's stores on the map, near `center`. */
export function locateStores(stores: StoreResult[], center: Coordinates, signal?: AbortSignal) {
  return request<LocatedStore[]>("/api/stores/locate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({
      ...center,
      stores: stores.map(({ name, address }) => ({ name, address })),
    }),
  });
}

/** Travel from `origin` to each destination, in the same order (null when there's no route). */
export function travelTimes(origin: Coordinates, destinations: Coordinates[], mode: TravelMode, signal?: AbortSignal) {
  return request<(Travel | null)[]>("/api/travel", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({ origin, destinations, mode }),
  });
}
