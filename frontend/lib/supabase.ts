import { createClient, type Session } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL;
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

/** The Supabase client, or null when the two keys are missing from frontend/.env.local. */
export const supabase = url && publishableKey ? createClient(url, publishableKey) : null;

/**
 * The session saved on this device at the last sign-in, read straight from storage, so the
 * app can open without waiting for Supabase to confirm it (it may need the network to renew
 * an expired token). Supabase's own answer replaces it moments later. undefined = none saved.
 */
export function savedSession(): Session | undefined {
  if (!supabase) return undefined;
  try {
    // supabase-js's default storage key: sb-<project ref>-auth-token
    const key = `sb-${new URL(url).hostname.split(".")[0]}-auth-token`;
    const saved = JSON.parse(localStorage.getItem(key) ?? "null");
    return saved?.user?.id ? (saved as Session) : undefined;
  } catch {
    return undefined;
  }
}
