// The store comparison for the current list, shared by the compare and map pages
// so both show the same stores in the same order.

import { useEffect, useRef, useState } from "react";
import { type CompareResponse, compareList, type ListItem, type SavedLocation, type StoreResult } from "./api";

export type CompareState =
  | { status: "idle" }
  | { status: "loading"; data?: CompareResponse }
  | { status: "done"; data: CompareResponse }
  | { status: "error"; error: string; data?: CompareResponse };

export type SortOrder = "price" | "distance";

export type CompareFilters = {
  maxPrice: number | null; // null = no limit
  maxDistance: number;
  sortOrder: SortOrder;
  fullListOnly: boolean;
};

export const DEFAULT_FILTERS: CompareFilters = {
  maxPrice: null,
  maxDistance: 10,
  sortOrder: "price",
  fullListOnly: false,
};

// The top of the distance slider means "any distance".
export const DISTANCE_CEILING = 25;

/**
 * Fetches the comparison while `active` (on the compare or map page) and keeps it
 * between pages, refetching only when something the backend uses changes.
 */
export function useComparison(location: SavedLocation, items: ListItem[], active: boolean) {
  const [state, setState] = useState<CompareState>({ status: "idle" });
  const [attempt, setAttempt] = useState(0);
  const fetchedKey = useRef<string | null>(null);

  const requestKey = JSON.stringify([
    location.canonicalName,
    location.lat, // stores and distances are measured from the exact point
    location.lng,
    items.map((item) => [item.id, item.quantity, item.anyBrand]),
  ]);

  useEffect(() => {
    if (!active || items.length === 0 || fetchedKey.current === requestKey) return;
    fetchedKey.current = requestKey;
    const controller = new AbortController();
    let finished = false;
    setState((previous) => ({ status: "loading", data: "data" in previous ? previous.data : undefined }));
    compareList(location, items, controller.signal)
      .then((data) => setState({ status: "done", data }))
      .catch((error: Error) => {
        if (controller.signal.aborted) return;
        fetchedKey.current = null; // try again next time
        setState((previous) => ({
          status: "error",
          error: error.message,
          data: "data" in previous ? previous.data : undefined,
        }));
      })
      .finally(() => {
        finished = true;
      });
    return () => {
      if (!finished) fetchedKey.current = null; // cancelled: fetch again when needed
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, requestKey, attempt]);

  function retry() {
    fetchedKey.current = null;
    setAttempt((count) => count + 1);
  }

  return { state, retry };
}

/** The stores the compare page shows for these filters, in the order it shows them. */
export function arrangeStores(stores: StoreResult[], filters: CompareFilters) {
  const priceCeiling = Math.max(10, Math.ceil(Math.max(0, ...stores.map((store) => store.total))));
  const priceLimit = filters.maxPrice === null ? priceCeiling : Math.min(filters.maxPrice, priceCeiling);
  const anyDistance = filters.maxDistance >= DISTANCE_CEILING;

  const visibleStores = stores.filter(
    (store) =>
      store.total <= priceLimit &&
      (anyDistance || store.distance === null || store.distance <= filters.maxDistance) &&
      (!filters.fullListOnly || store.itemsFound === store.itemsTotal),
  );

  const distanceOf = (store: StoreResult) => store.distance ?? Infinity;
  const byPriority = (a: StoreResult, b: StoreResult) =>
    filters.sortOrder === "price"
      ? a.total - b.total || distanceOf(a) - distanceOf(b)
      : distanceOf(a) - distanceOf(b) || a.total - b.total;

  const fullStores = visibleStores.filter((store) => store.itemsFound === store.itemsTotal).sort(byPriority);
  const partialStores = visibleStores
    .filter((store) => store.itemsFound < store.itemsTotal)
    .sort((a, b) => b.itemsFound - a.itemsFound || byPriority(a, b));

  const cheapest = fullStores.reduce<StoreResult | null>((best, s) => (!best || s.total < best.total ? s : best), null);
  const closest = fullStores.reduce<StoreResult | null>(
    (best, s) => (s.distance !== null && (!best || s.distance < distanceOf(best)) ? s : best),
    null,
  );
  const badgesFor = (store: StoreResult) =>
    [store === cheapest && "Lowest price", store === closest && "Closest"].filter(Boolean) as string[];

  return { priceCeiling, priceLimit, anyDistance, visibleStores, fullStores, partialStores, badgesFor };
}
