// A signed-in user's saved preferences. They live in the Supabase `profiles` table
// (one row per user, readable and writable only by that user).

import { createContext, useContext } from "react";
import { type CompareFilters, DEFAULT_FILTERS, type SortOrder } from "./comparison";
import { supabase } from "./supabase";

export const STORE_CHOICES = [
  "Walmart",
  "Target",
  "Costco",
  "Trader Joe's",
  "Whole Foods",
  "Aldi",
  "Stop & Shop",
  "Market Basket",
  "Star Market",
];

// The kinds of food and goods the user buys most. Tapping one on the list page searches for it.
export const CATEGORIES = [
  "Fruit",
  "Vegetables",
  "Dairy & eggs",
  "Meat & seafood",
  "Bakery",
  "Drinks",
  "Snacks",
  "Pantry",
  "Household",
];

// The word added to a search while a category is selected ("apple" + Fruit -> "apple fruit").
export const CATEGORY_WORD: Record<string, string> = {
  Fruit: "fruit",
  Vegetables: "vegetable",
  "Dairy & eggs": "dairy",
  "Meat & seafood": "meat",
  Bakery: "bakery",
  Drinks: "drink",
  Snacks: "snack",
  Pantry: "pantry",
  Household: "household",
};

export type Preferences = {
  preferredStores: string[];
  preferredCategories: string[];
  maxDistanceMiles: number;
  priority: SortOrder;
  maxBudget: number | null; // null = no limit
};

export const DEFAULT_PREFERENCES: Preferences = {
  preferredStores: [],
  preferredCategories: [],
  maxDistanceMiles: DEFAULT_FILTERS.maxDistance,
  priority: DEFAULT_FILTERS.sortOrder,
  maxBudget: null,
};

const PreferencesContext = createContext<Preferences | null>(null);
export const PreferencesProvider = PreferencesContext.Provider;

/** The user's saved preferences, or null when they skipped them or the app runs without a login. */
export const usePreferences = () => useContext(PreferencesContext);

/** The compare page's starting filters for these preferences. */
export function filtersFrom(preferences: Preferences | null): CompareFilters {
  if (!preferences) return DEFAULT_FILTERS;
  return {
    ...DEFAULT_FILTERS,
    maxDistance: preferences.maxDistanceMiles,
    sortOrder: preferences.priority,
    maxPrice: preferences.maxBudget,
  };
}

export function isPreferredStore(preferences: Preferences | null, storeName: string) {
  const name = storeName.toLowerCase();
  return !!preferences && preferences.preferredStores.some((store) => name.includes(store.toLowerCase()));
}

/** The user's row from the profiles table, or null if they have not saved preferences yet. */
export async function loadPreferences(userId: string): Promise<Preferences | null> {
  const { data, error } = await supabase!.from("profiles").select("*").eq("id", userId).maybeSingle();
  if (error) throw new Error(error.message);
  if (!data) return null;
  return {
    preferredStores: data.preferred_stores ?? [],
    preferredCategories: data.preferred_categories ?? [],
    maxDistanceMiles: Number(data.max_distance_miles),
    priority: data.priority,
    maxBudget: data.max_budget === null ? null : Number(data.max_budget),
  };
}

/** Creates the user's row, or updates it if it already exists. */
export async function savePreferences(userId: string, preferences: Preferences) {
  const { error } = await supabase!.from("profiles").upsert({
    id: userId,
    preferred_stores: preferences.preferredStores,
    preferred_categories: preferences.preferredCategories,
    max_distance_miles: preferences.maxDistanceMiles,
    priority: preferences.priority,
    max_budget: preferences.maxBudget,
    updated_at: new Date().toISOString(),
  });
  if (error) throw new Error(error.message);
}
