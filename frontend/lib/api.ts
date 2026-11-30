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
  query: string; // the search as sent, in one spelling ("1/2 Gal" -> "half gallon")
  location: string;
  fetchedAt: number;
  products: Product[];
  /** Few nearby stores had it, so the search was also run with Google's "Nearby" filter... */
  nearbySearch: boolean;
  /** ...and/or these other phrasings of it. */
  alsoSearched: string[];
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
  /** Where the price came from: Google Shopping, or the store's own website (a store check). */
  source: "google_shopping" | "store_website";
  /** Stock at that branch, from a store check only. */
  stock: "in_stock" | "low_stock" | "unknown" | null;
};

/** The store's own website was checked for this branch. */
export type WebsiteCheck = {
  site: string; // e.g. "target.com"
  checkedAt: number;
  branchName: string | null;
  branchAddress: string | null;
  notes: string | null;
  outOfStock: string[]; // item ids out of stock at this branch
  notFound: string[]; // item ids the site's search didn't confirm (Google Shopping's data is kept)
  notChecked: string[]; // item ids not checked on the site in the last 6 hours
};

/** A brick-and-mortar store (grocery, convenience, pharmacy, big-box). */
export type StoreResult = {
  name: string;
  total: number;
  distance: number | null;
  driveMinutes: number | null;
  distanceSource: "google_shopping" | "google_maps" | null;
  address: string | null;
  website: string | null; // the branch's website, from Google Places
  placeId: string | null;
  lat: number | null; // the branch's position, when Checki found it
  lng: number | null;
  itemsFound: number;
  itemsTotal: number;
  missing: string[];
  lines: StoreLine[];
  websiteCheck: WebsiteCheck | null;
};

/** A grocery store near you (Google Places) that Google Shopping has no prices from for this list. */
export type OtherStore = {
  name: string;
  address: string | null;
  distance: number | null;
  website: string | null;
  placeId: string;
  websiteCheck: WebsiteCheck | null; // checked in the last 6 hours, but nothing in stock was found
};

export type CompareResponse = {
  location: string;
  itemsTotal: number;
  fetchedAt: number;
  warnings: string[];
  stores: StoreResult[];
  otherStores: OtherStore[];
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

/** A typed street address as a location: its exact point, shopping from its ZIP code. */
export function locationFromAddress(address: string, signal?: AbortSignal) {
  const params = new URLSearchParams({ q: address });
  return request<SavedLocation>(`/api/locations/address?${params}`, { signal });
}

/** The browser's current position as a location: that exact point, shopping from its ZIP code. */
export function locationHere(point: Coordinates, signal?: AbortSignal) {
  const params = new URLSearchParams({ lat: String(point.lat), lng: String(point.lng) });
  return request<SavedLocation>(`/api/locations/here?${params}`, { signal });
}

function compareItems(items: ListItem[]) {
  return items.map(({ id, query, title, quantity, price, anyBrand }) => ({ id, query, title, quantity, price, anyBrand }));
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
      items: compareItems(items),
    }),
  });
}

export type Health = {
  ok: boolean;
  serpapiConfigured: boolean;
  placesConfigured: boolean;
  storeChecksConfigured: boolean;
};

export function getHealth(signal?: AbortSignal) {
  return request<Health>("/api/health", { signal });
}

/** A check of one store's own website (Browser Use), running in the background on the server. */
export type StoreCheckJob = {
  id: string;
  storeName: string;
  status: "running" | "done" | "failed";
  site: string | null;
  error: string | null;
  startedAt: number;
  finishedAt: number | null;
  reusedItems: number; // items whose check from the last 6 hours was reused
  checkingItems: number; // items the website is being searched for
};

/** A store a website check can run on: a compared store, or a nearby one without prices. */
export type CheckableStore = { name: string; address: string | null };

/**
 * Start checking a store's website for the list. Items checked there in the last 6 hours are reused
 * (the job can come back already done); the rest take a few minutes and cost Browser Use credits.
 */
export function startStoreCheck(store: CheckableStore, items: ListItem[], center: Coordinates) {
  return request<StoreCheckJob>("/api/store-checks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ storeName: store.name, address: store.address, ...center, items: compareItems(items) }),
  });
}

export function getStoreCheck(id: string, signal?: AbortSignal) {
  return request<StoreCheckJob>(`/api/store-checks/${encodeURIComponent(id)}`, { signal });
}

/** One stop of a trip plan: the list items to buy at this store. */
export type TripStop = {
  storeName: string;
  address: string | null;
  distance: number | null;
  lat: number | null;
  lng: number | null;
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
      stores: stores.map(({ name, address, distance, lat, lng, lines }) => ({
        name,
        address,
        distance,
        lat,
        lng,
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
export function locateStores(
  stores: { name: string; address: string | null }[],
  center: Coordinates,
  signal?: AbortSignal,
) {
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

/** A round trip from `origin` through every stop and back, in the order Google picked. */
export type TripRoute = {
  order: number[]; // indexes into the stops sent, in visiting order
  seconds: number;
  meters: number;
  legs: Travel[]; // home -> first stop, ..., last stop -> home
  path: [number, number][]; // [lng, lat]
};

export function tripRoute(origin: Coordinates, stops: Coordinates[], mode: "DRIVE" | "WALK", signal?: AbortSignal) {
  return request<TripRoute>("/api/trip-route", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({ origin, stops, mode }),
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
