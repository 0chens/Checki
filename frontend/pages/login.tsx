import type { Session } from "@supabase/supabase-js";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { UserIdContext } from "../lib/cloudState";
import {
  DEFAULT_PREFERENCES,
  loadPreferences,
  type Preferences,
  PreferencesProvider,
  savePreferences,
} from "../lib/preferences";
import { savedSession, supabase } from "../lib/supabase";
import { isNative } from "../lib/native";
import PreferencesPage from "./preferences";

const field = { display: "grid", gap: 6, fontSize: 14 } as const;
const input = {
  border: "1px solid var(--teal)",
  borderRadius: 20,
  padding: "9px 14px",
  font: "inherit",
  background: "var(--paper)",
  color: "var(--navy)",
} as const;
const primary = {
  background: "var(--navy)",
  color: "var(--cream)",
  borderRadius: 24,
  padding: "11px 20px",
  fontSize: 14,
  textDecoration: "none",
} as const;

/**
 * Shows the log in / sign up form until the user is signed in. Then it loads their
 * saved preferences (asking for them the first time) and shows the app.
 * Without the Supabase keys in frontend/.env.local the app opens with no login.
 */
const preferencesKey = (userId: string) => `checki.preferences.${userId}`;

/** This device's copy of a user's preferences: undefined = none yet, null = they have none. */
function cachedPreferences(userId: string): Preferences | null | undefined {
  try {
    const saved = localStorage.getItem(preferencesKey(userId));
    return saved === null ? undefined : (JSON.parse(saved) as Preferences | null);
  } catch {
    return undefined;
  }
}

function cachePreferences(userId: string, preferences: Preferences | null) {
  try {
    localStorage.setItem(preferencesKey(userId), JSON.stringify(preferences));
  } catch {
    // Only a speed-up; the next launch loads them from Supabase again.
  }
}

export default function LoginGate({ children }: { children: ReactNode }) {
  // Starts from the session saved on this device, so a returning user sees the app at once.
  const [session, setSession] = useState<Session | null | undefined>(savedSession);
  const [signUp, setSignUp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // undefined = still loading, null = nothing saved yet
  const [preferences, setPreferences] = useState<Preferences | null | undefined>(undefined);
  const [editing, setEditing] = useState(false);
  const [skipped, setSkipped] = useState(false);

  useEffect(() => {
    if (!supabase) return;
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  const userId = session?.user.id;
  useEffect(() => {
    if (!userId) return;
    // Show the preferences saved on this device right away; Supabase's copy replaces them.
    const cached = cachedPreferences(userId);
    setPreferences(cached);
    setSkipped(false);
    loadPreferences(userId)
      .then((loaded) => {
        cachePreferences(userId, loaded);
        setPreferences(loaded);
      })
      .catch((err: Error) => {
        if (cached !== undefined) return; // keep using this device's copy
        setError(err.message);
        setPreferences(null);
      });
  }, [userId]);

  if (!supabase) return <>{children}</>;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim();
    const password = String(form.get("password"));
    const username = String(form.get("username") ?? "").trim();

    setError("");
    setNotice("");
    if (signUp && !username) {
      setError("Enter a username.");
      return;
    }

    setBusy(true);
    try {
      if (signUp) {
        const { data, error } = await supabase!.auth.signUp({
          email,
          password,
          // The app's own origin (capacitor://localhost) can't open from an email, so the app
          // leaves the link to Supabase's Site URL.
          options: { data: { username }, ...(isNative ? {} : { emailRedirectTo: window.location.origin }) },
        });
        if (error) throw error;
        if (!data.session) setNotice("Check your email for a link to confirm your account.");
      } else {
        const { error } = await supabase!.auth.signInWithPassword({ email, password });
        if (error) throw error;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSavePreferences(next: Preferences) {
    setBusy(true);
    setError("");
    try {
      await savePreferences(userId!, next);
      cachePreferences(userId!, next);
      setPreferences(next);
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save your preferences.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLogOut() {
    // The list and searches belong to the account, so the next person on this browser must not see them.
    ["checki.list", "checki.recentSearches", "checki.tripChecked", preferencesKey(userId!)].forEach((key) =>
      localStorage.removeItem(key),
    );
    await supabase!.auth.signOut();
  }

  if (session === undefined) return <p style={{ textAlign: "center" }}>Loading Checki…</p>;

  if (session) {
    if (preferences === undefined) return <p style={{ textAlign: "center" }}>Loading your preferences…</p>;

    if (editing || (preferences === null && !skipped)) {
      return (
        <PreferencesPage
          initial={preferences ?? DEFAULT_PREFERENCES}
          busy={busy}
          error={error}
          onSave={handleSavePreferences}
          onSkip={() => {
            setError("");
            setSkipped(true);
            setEditing(false);
          }}
        />
      );
    }

    return (
      <UserIdContext.Provider value={session.user.id}>
        <PreferencesProvider value={preferences}>
          {children}
          <div className="account-links">
            <button type="button" onClick={() => setEditing(true)}>
              Preferences
            </button>
            <button type="button" onClick={handleLogOut}>
              Log out ({session.user.user_metadata?.username || session.user.email})
            </button>
          </div>
        </PreferencesProvider>
      </UserIdContext.Provider>
    );
  }

  return (
    <main className="app" style={{ maxWidth: 460 }}>
      <header className="page-header">
        <div className="topbar">
          <span className="logo">
            checki<span>.</span>
          </span>
        </div>
        <h1>{signUp ? "Create your Checki account." : "Log in to Checki."}</h1>
      </header>
      <div className="content">
        <form key={String(signUp)} onSubmit={handleSubmit} style={{ display: "grid", gap: 14 }}>
          {signUp && (
            <label style={field}>
              Username
              <input name="username" autoComplete="username" maxLength={40} required style={input} />
            </label>
          )}
          <label style={field}>
            Email
            <input name="email" type="email" autoComplete="email" required style={input} />
          </label>
          <label style={field}>
            Password
            <input
              name="password"
              type="password"
              autoComplete={signUp ? "new-password" : "current-password"}
              minLength={signUp ? 8 : undefined}
              required
              style={input}
            />
          </label>
          <button type="submit" disabled={busy} style={primary}>
            {busy ? "Please wait…" : signUp ? "Create account" : "Log in"}
          </button>
        </form>
        <p style={{ fontSize: 14 }}>
          {signUp ? "Already have an account?" : "New to Checki?"}{" "}
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setSignUp(!signUp);
              setError("");
              setNotice("");
            }}
          >
            {signUp ? "Log in" : "Create account"}
          </button>
        </p>
        {error && <p role="alert" style={{ color: "var(--alert)" }}>{error}</p>}
        {notice && <p role="status">{notice}</p>}
      </div>
    </main>
  );
}
