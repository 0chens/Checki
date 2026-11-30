import { useCallback, useEffect, useRef, useState } from "react";
import LocationPicker from "../components/locationPicker";
import {
  DEFAULT_LOCATION,
  type ListItem,
  type Product,
  type SavedLocation,
  type SearchResponse,
  searchProducts,
} from "../lib/api";
import { itemsCloud, recentSearchesCloud, useCloudState } from "../lib/cloudState";
import { type CompareFilters, useComparison } from "../lib/comparison";
import { filtersFrom, usePreferences } from "../lib/preferences";
import { useStoreChecks } from "../lib/storeChecks";
import { usePersistentState, useHashRoute } from "../lib/utils";
import ComparePage from "./compare";
import GroceryListPage from "./groceryList";
import MapPage from "./map";
import TripPage from "./tripPlan";

export type SearchState =
  | { status: "idle"; query: string }
  | { status: "loading"; query: string; data?: SearchResponse }
  | { status: "done"; query: string; data: SearchResponse }
  | { status: "error"; query: string; error: string };

const HEADINGS = {
  list: {
    title: "Build your grocery list.",
    subtitle: "Search real products near you, then tap the ones you want to buy.",
  },
  compare: {
    title: "Find your best grocery store.",
    subtitle: "Compare your entire grocery list by price or distance.",
  },
  trip: {
    title: "Plan your shopping trip.",
    subtitle: "Split your list across a few stores to pay less, then check items off as you shop.",
  },
  map: {
    title: "See your stores on the map.",
    subtitle: "The stores from your comparison, with hours, phone numbers and travel times.",
  },
};

export default function Checki() {
  const route = useHashRoute();
  const [location, setLocation] = usePersistentState<SavedLocation>("checki.location", DEFAULT_LOCATION);
  // Saved to the user's Supabase account when signed in (see lib/cloudState.ts).
  const [items, setItems] = useCloudState<ListItem[]>("checki.list", [], itemsCloud);
  const [recentSearches, setRecentSearches] = useCloudState<string[]>("checki.recentSearches", [], recentSearchesCloud);
  const [search, setSearch] = useState<SearchState>({ status: "idle", query: "" });
  const searchController = useRef<AbortController | null>(null);
  // One comparison and one set of filters for both the compare page and the store map.
  const comparison = useComparison(location, items, route !== "list");
  // The filters start from the user's saved preferences (the defaults when they have none).
  const preferences = usePreferences();
  const [compareFilters, setCompareFilters] = useState<CompareFilters>(() => filtersFrom(preferences));
  // Store website checks outlive page switches; a finished one refetches the comparison.
  const storeChecks = useStoreChecks(location, items, comparison.retry);

  const runSearch = useCallback(
    (query: string) => {
      const trimmed = query.trim();
      if (trimmed.length < 2) return;
      setRecentSearches((previous) =>
        [trimmed, ...previous.filter((text) => text.toLowerCase() !== trimmed.toLowerCase())].slice(0, 8),
      );
      searchController.current?.abort();
      const controller = new AbortController();
      searchController.current = controller;
      setSearch((previous) => ({
        status: "loading",
        query: trimmed,
        data: "data" in previous ? previous.data : undefined,
      }));
      searchProducts(trimmed, location, controller.signal)
        .then((data) => setSearch({ status: "done", query: trimmed, data }))
        .catch((error: Error) => {
          if (!controller.signal.aborted) setSearch({ status: "error", query: trimmed, error: error.message });
        });
    },
    [location, setRecentSearches],
  );

  // Results are location-specific: refresh the current search when the location changes
  // (two addresses can share a Google Shopping location but have different nearby stores).
  const locationKey = `${location.canonicalName}|${location.lat}|${location.lng}`;
  const searchedLocation = useRef(locationKey);
  useEffect(() => {
    if (searchedLocation.current === locationKey) return;
    searchedLocation.current = locationKey;
    if (search.query) runSearch(search.query);
  }, [locationKey, runSearch, search.query]);

  function toggleProduct(product: Product, query: string) {
    setItems((current) =>
      current.some((item) => item.id === product.id)
        ? current.filter((item) => item.id !== product.id)
        : [
            ...current,
            {
              id: product.id,
              title: product.title,
              query,
              thumbnail: product.thumbnail,
              price: product.minPrice,
              quantity: 1,
              anyBrand: false,
            },
          ],
    );
  }

  function updateItem(id: string, changes: Partial<ListItem>) {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...changes } : item)));
  }

  function removeItem(id: string) {
    setItems((current) => current.filter((item) => item.id !== id));
  }

  const heading = HEADINGS[route];

  return (
    <main className="app">
      <header className="page-header">
        <div className="topbar">
          <a className="logo" href="#/list" aria-label="Checki home">
            {/* Icon's drawing area */}
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
              {/* grocery cart drawing */}
              <path d="m8 4-4 7m12-7 4 7M2 11h20l-3 10H5L2 11Zm6 3 1 4m7-4-1 4M12 14v4" />
            </svg>
            checki<span>.</span>
          </a>
          <LocationPicker location={location} onChange={setLocation} />
        </div>
        <h1>{heading.title}</h1>
        <p>{heading.subtitle}</p>
        <nav className="nav-tabs" aria-label="Steps">
          <a href="#/list" aria-current={route === "list" ? "page" : undefined}>
            1 · Grocery list
            {items.length > 0 && <span className="count-pill">{items.length}</span>}
          </a>
          <a href="#/compare" aria-current={route === "compare" ? "page" : undefined}>
            2 · Compare stores
          </a>
          <a href="#/trip" aria-current={route === "trip" ? "page" : undefined}>
            3 · Trip plan
          </a>
          <a href="#/map" aria-current={route === "map" ? "page" : undefined}>
            4 · Store map
          </a>
        </nav>
      </header>

      <div className="content">
        {route === "list" ? (
          <GroceryListPage
            location={location}
            items={items}
            search={search}
            recentSearches={recentSearches}
            onClearRecent={() => setRecentSearches([])}
            onSearch={runSearch}
            onToggleProduct={toggleProduct}
            onUpdateItem={updateItem}
            onRemoveItem={removeItem}
            onClearList={() => setItems([])}
          />
        ) : route === "compare" ? (
          <ComparePage
            location={location}
            onLocationChange={setLocation}
            items={items}
            comparison={comparison.state}
            onRetry={comparison.retry}
            filters={compareFilters}
            onFiltersChange={setCompareFilters}
            storeChecks={storeChecks}
          />
        ) : route === "trip" ? (
          <TripPage location={location} onLocationChange={setLocation} items={items} comparison={comparison.state} filters={compareFilters} />
        ) : (
          <MapPage location={location} items={items} comparison={comparison.state} filters={compareFilters} />
        )}
      </div>
    </main>
  );
}
