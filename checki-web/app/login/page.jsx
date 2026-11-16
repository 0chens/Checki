"use client";

import { useEffect, useState } from "react";
import { createClient } from "@supabase/supabase-js";

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
const publishableKey = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
// Yuvraj's Checki app (frontend/ on the mvp branch). Set the env vars to point elsewhere.
const appUrl = process.env.NEXT_PUBLIC_CHECKI_APP_URL || "http://localhost:5173/";
const mapUrl = process.env.NEXT_PUBLIC_CHECKI_MAP_URL || appUrl + "#/map";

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

  const dim = (style) => (busy ? { ...style, opacity: 0.5, cursor: "not-allowed" } : style);

  return (
    <main style={styles.page}>
      <section style={styles.card}>
        {!supabase ? (
          <p role="alert">Add your Supabase URL and publishable key to .env.local.</p>
        ) : session === undefined ? (
          <p role="status">Loading Checki…</p>
        ) : session ? (
          <>
            <h1 style={styles.title}>
              Hi, {session.user.user_metadata?.username || session.user.email}!
            </h1>
            <a href={appUrl}
              style={{ ...styles.button, display: "inline-block", textDecoration: "none" }}>
              Continue to Checki
            </a>
            <p><a href={mapUrl} style={styles.link}>Open the grocery map</a></p>
            <p>
              <button type="button" disabled={busy} onClick={handleSignOut}
                style={dim(styles.link)}>
                Log out
              </button>
            </p>
          </>
        ) : (
          <>
            <h1 style={styles.title}>
              {signUp ? "Create your Checki account" : "Log in to Checki"}
            </h1>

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

              <button type="submit" disabled={busy} style={dim(styles.button)}>
                {busy ? "Please wait…" : signUp ? "Create account" : "Log in"}
              </button>
            </form>

            <p>
              {signUp ? "Already have an account?" : "New to Checki?"}{" "}
              <button type="button" disabled={busy} style={dim(styles.link)} onClick={() => {
                setSignUp(!signUp);
                setError("");
                setNotice("");
              }}>
                {signUp ? "Log in" : "Create account"}
              </button>
            </p>
          </>
        )}

        {error && <p role="alert" style={styles.error}>{error}</p>}
        {notice && <p role="status" style={styles.notice}>{notice}</p>}
      </section>
    </main>
  );
}

const BEIGE = "#FAF7EF";
const GREEN = "#468189";
const DARK_GREEN = "#28575C";

// Same palette and look as frontend/pages/onboarding.jsx.
const styles = {
  page: {
    background: BEIGE,
    color: DARK_GREEN,
    minHeight: "100vh",
    padding: "50px 20px",
    fontFamily: "Arial, sans-serif",
    textAlign: "center",
  },
  card: { maxWidth: 400, margin: "0 auto", display: "grid", gap: 20 },
  title: { fontSize: 36, lineHeight: 1.2, fontWeight: "bold" },
  form: { display: "grid", gap: 14, textAlign: "left" },
  field: { display: "grid", gap: 6 },
  input: {
    background: "#F3F3E8",
    color: DARK_GREEN,
    border: "2px solid #B5D0C5",
    borderRadius: 8,
    padding: 12,
    fontSize: 16,
  },
  button: {
    background: GREEN,
    color: BEIGE,
    border: "none",
    padding: "14px 40px",
    borderRadius: 10,
    fontSize: 18,
    cursor: "pointer",
    justifySelf: "center",
    marginTop: 10,
  },
  link: {
    background: "none",
    border: "none",
    padding: 0,
    color: GREEN,
    font: "inherit",
    textDecoration: "underline",
    cursor: "pointer",
  },
  error: { color: "#B54D46" },
  notice: { color: GREEN, fontWeight: "bold" },
};
