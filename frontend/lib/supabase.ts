import { createClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL;
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

/** The Supabase client, or null when the two keys are missing from frontend/.env.local. */
export const supabase = url && publishableKey ? createClient(url, publishableKey) : null;
