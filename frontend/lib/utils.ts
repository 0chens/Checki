import { useEffect, useState } from "react";

export function money(value: number) {
  return `$${value.toFixed(2)}`;
}

export function timeAgo(epochSeconds: number) {
  const minutes = Math.round((Date.now() / 1000 - epochSeconds) / 60);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return `${hours} hr ago`;
}

/** "Boston,Massachusetts,United States" -> "Boston, Massachusetts" */
export function placeLabel(canonicalName: string) {
  const parts = canonicalName.split(",");
  if (parts.length > 1 && parts[parts.length - 1] === "United States") parts.pop();
  return parts.join(", ");
}

/** useState that survives reloads. Storage can be unavailable, so it never throws. */
export function usePersistentState<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = localStorage.getItem(key);
      return saved ? (JSON.parse(saved) as T) : initial;
    } catch {
      return initial;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Private mode or blocked storage: keep working in memory.
    }
  }, [key, value]);

  return [value, setValue] as const;
}

export type Route = "list" | "compare" | "trip";

export function useHashRoute(): Route {
  const read = (): Route => {
    if (window.location.hash === "#/compare") return "compare";
    if (window.location.hash === "#/trip") return "trip";
    // The store map tab was removed; its old links open Compare stores.
    if (window.location.hash === "#/map") return "compare";
    return "list";
  };
  const [route, setRoute] = useState<Route>(read);

  useEffect(() => {
    const onChange = () => {
      setRoute(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  return route;
}
