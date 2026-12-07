// Keeps the grocery list and recent searches in Supabase for signed-in users, so they
// follow the user to any browser. The browser copy stays as a cache; without a login
// the app works exactly as before.
//   grocery list     -> table grocery_items (one row per item)
//   recent searches  -> column profiles.recent_searches
// Both tables only allow a user to read and change their own rows.

import { createContext, useContext, useEffect, useRef } from "react";
import type { ListItem } from "./api";
import { onAppForeground } from "./native";
import { supabase } from "./supabase";
import { usePersistentState } from "./utils";

/** The signed-in user's id, or null when the app runs without a login. */
export const UserIdContext = createContext<string | null>(null);

export type Cloud<T> = {
  /** The saved value, or null when nothing is saved yet. */
  load: (userId: string) => Promise<T | null>;
  save: (userId: string, value: T) => Promise<void>;
};

/** What usePersistentState does, plus saving to Supabase when a user is signed in. */
export function useCloudState<T extends unknown[]>(key: string, initial: T, cloud: Cloud<T>) {
  const userId = useContext(UserIdContext);
  const [value, setValue] = usePersistentState<T>(key, initial);
  const latest = useRef(value);
  latest.current = value;
  const loaded = useRef(false);
  // The value as last loaded from or saved to Supabase (JSON), so a value that just came from
  // there isn't saved straight back.
  const synced = useRef<string | null>(null);
  // A change is waiting to be saved; reloading now would throw it away.
  const pending = useRef(false);

  // On sign-in: take the saved value, or upload what this browser already had.
  useEffect(() => {
    if (!userId) return;
    loaded.current = false;
    let cancelled = false;
    cloud
      .load(userId)
      .then((saved) => {
        if (cancelled) return;
        if (saved && saved.length > 0) {
          synced.current = JSON.stringify(saved);
          setValue(saved);
        } else if (latest.current.length > 0) return cloud.save(userId, latest.current);
      })
      .catch((error: Error) => console.error(`Could not load ${key}:`, error.message))
      .finally(() => {
        if (!cancelled) loaded.current = true;
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId]);

  // After that, save every change (waiting a moment so quick changes go out together).
  useEffect(() => {
    if (!userId || !loaded.current) return;
    const json = JSON.stringify(value);
    if (json === synced.current) return;
    pending.current = true;
    const timer = setTimeout(() => {
      cloud
        .save(userId, value)
        .then(() => {
          synced.current = json;
        })
        .catch((error: Error) => console.error(`Could not save ${key}:`, error.message))
        .finally(() => {
          pending.current = false;
        });
    }, 500);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId, value]);

  // Coming back to the app: pick up changes made on another device (a phone and a laptop
  // signed in to the same account), unless a change made here is still being saved.
  useEffect(() => {
    if (!userId) return;
    return onAppForeground(() => {
      if (!loaded.current || pending.current) return;
      cloud
        .load(userId)
        .then((saved) => {
          if (!saved || pending.current) return;
          synced.current = JSON.stringify(saved);
          setValue(saved);
        })
        .catch((error: Error) => console.error(`Could not refresh ${key}:`, error.message));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId]);

  return [value, setValue] as const;
}

export const itemsCloud: Cloud<ListItem[]> = {
  async load(userId) {
    const { data, error } = await supabase!
      .from("grocery_items")
      .select("*")
      .eq("user_id", userId)
      .order("added_at")
      .order("id");
    if (error) throw new Error(error.message);
    return data.map((row) => ({
      id: row.product_id,
      title: row.title,
      query: row.query,
      thumbnail: row.thumbnail,
      price: Number(row.price ?? 0),
      quantity: row.quantity,
      anyBrand: row.any_brand,
    }));
  },

  async save(userId, items) {
    // Remove the rows for items that are no longer on the list, then add or update the rest.
    const existing = await supabase!.from("grocery_items").select("product_id").eq("user_id", userId);
    if (existing.error) throw new Error(existing.error.message);
    const kept = new Set(items.map((item) => item.id));
    const removed = existing.data.map((row) => row.product_id).filter((id) => !kept.has(id));
    if (removed.length > 0) {
      const { error } = await supabase!.from("grocery_items").delete().eq("user_id", userId).in("product_id", removed);
      if (error) throw new Error(error.message);
    }
    if (items.length === 0) return;
    const { error } = await supabase!.from("grocery_items").upsert(
      items.map((item) => ({
        user_id: userId,
        product_id: item.id,
        title: item.title,
        query: item.query,
        thumbnail: item.thumbnail,
        price: item.price,
        quantity: item.quantity,
        any_brand: item.anyBrand,
      })),
      { onConflict: "user_id,product_id" },
    );
    if (error) throw new Error(error.message);
  },
};

export const recentSearchesCloud: Cloud<string[]> = {
  async load(userId) {
    const { data, error } = await supabase!.from("profiles").select("recent_searches").eq("id", userId).maybeSingle();
    if (error) throw new Error(error.message);
    return data?.recent_searches ?? null;
  },

  async save(userId, searches) {
    const { error } = await supabase!.from("profiles").upsert({ id: userId, recent_searches: searches });
    if (error) throw new Error(error.message);
  },
};
