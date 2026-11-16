"use client";

import { useEffect, useState } from "react";
import { createClient } from "@supabase/supabase-js";

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
const publishableKey = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
const mapUrl = process.env.NEXT_PUBLIC_CHECKI_MAP_URL;

const supabase = supabaseUrl && publishableKey
  ? createClient(supabaseUrl, publishableKey)
  : null;

export default function LoginPage() {
  const [session, setSession] = useState(undefined);
  const [signUp, setSignUp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!supabase) return;

    const { data: { subscription } } = supabase.auth.onAuthStateChange(
      (_event, nextSession) => setSession(nextSession)
    );

    return () => subscription.unsubscribe();
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = form.get("email").trim();
    const password = form.get("password");
    const username = form.get("username")?.trim();

    setError("");
    setNotice("");

    if (signUp && !username) {
      setError("Enter a username.");
      return;
    }

    setBusy(true);
    try {
      if (signUp) {
        const { data, error } = await supabase.auth.signUp({
          email,
          password,
          options: {
            data: { username },
            emailRedirectTo: window.location.origin + "/login",
          },
        });

        if (error) throw error;
        if (!data.session) {
          setNotice("Check your email for a link to confirm your account.");
        }
      } else {
        const { error } = await supabase.auth.signInWithPassword({
          email,
          password,
        });
        if (error) throw error;
      }
    } catch (err) {
      setError(err.message || "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut() {
    setError("");
    setNotice("");
    setBusy(true);

    try {
      const { error } = await supabase.auth.signOut();
      if (error) throw error;
      setSignUp(false);
    } catch (err) {
      setError(err.message || "Couldn’t log out. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={styles.page}>
      <section style={styles.card}>
        {!supabase ? (
          <p role="alert">Add your Supabase URL and publishable key to .env.local.</p>
        ) : session === undefined ? (
          <p role="status">Loading Checki…</p>
        ) : session ? (
          <>
            <h1>Hi, {session.user.user_metadata?.username || session.user.email}!</h1>
            {mapUrl && <p><a href={mapUrl}>Open the grocery map</a></p>}
            <button type="button" disabled={busy} onClick={handleSignOut}>
              Log out
            </button>
          </>
        ) : (
          <>
            <h1>{signUp ? "Create your Checki account" : "Log in to Checki"}</h1>

            <form key={String(signUp)} onSubmit={handleSubmit} style={styles.form}>
              {signUp && (
                <label style={styles.field}>
                  Username
                  <input name="username" autoComplete="username"
                    maxLength={40} required style={styles.input} />
                </label>
              )}

              <label style={styles.field}>
                Email
                <input name="email" type="email" autoComplete="email"
                  required style={styles.input} />
              </label>

              <label style={styles.field}>
                Password
                <input name="password" type="password"
                  autoComplete={signUp ? "new-password" : "current-password"}
                  minLength={signUp ? 8 : undefined}
                  required style={styles.input} />
              </label>

              <button type="submit" disabled={busy} style={styles.button}>
                {busy ? "Please wait…" : signUp ? "Create account" : "Log in"}
              </button>
            </form>

            <p>
              {signUp ? "Already have an account?" : "New to Checki?"}{" "}
              <button type="button" disabled={busy} onClick={() => {
                setSignUp(!signUp);
                setError("");
                setNotice("");
              }}>
                {signUp ? "Log in" : "Create account"}
              </button>
            </p>
          </>
        )}

        {error && <p role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
      </section>
    </main>
  );
}

const styles = {
  page: {
    minHeight: "100vh",
    display: "grid",
    placeItems: "center",
    padding: 24,
    background: "#FAF7EF",
    color: "#28575C",
  },
  card: { width: "100%", maxWidth: 380 },
  form: { display: "grid", gap: 14 },
  field: { display: "grid", gap: 5 },
  input: {
    padding: 10,
    border: "1px solid #468189",
    borderRadius: 8,
    background: "#FFFDF7",
    color: "#28575C",
    font: "inherit",
  },
  button: {
    padding: 12,
    border: 0,
    borderRadius: 8,
    background: "#28575C",
    color: "#FAF7EF",
    font: "inherit",
  },
};