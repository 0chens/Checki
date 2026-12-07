// The bits that differ between the website and the iOS/Android app (Capacitor, see
// frontend/README.md): where the API lives, and how to ask for the user's position.

import { App } from "@capacitor/app";
import { Capacitor } from "@capacitor/core";
import { Geolocation } from "@capacitor/geolocation";
import type { Coordinates } from "./api";

/** True inside the iOS or Android app, false on the website. */
export const isNative = Capacitor.isNativePlatform();

/**
 * Where the API calls go. The website uses /api on its own origin (Vite proxies it to the
 * backend); the app has no proxy, so it calls the backend directly at VITE_MOBILE_API_URL.
 */
export const API_BASE = isNative
  ? (import.meta.env.VITE_MOBILE_API_URL || "http://localhost:8000").replace(/\/$/, "")
  : "";

/**
 * In the app, turn off page zoom (pinch, double tap, and iOS zooming into a focused field) so it
 * behaves like an app rather than a web page. The website keeps zoom for accessibility.
 */
export function setUpNativeApp() {
  if (!isNative) return;
  document.documentElement.classList.add("native");
  document
    .querySelector('meta[name="viewport"]')
    ?.setAttribute(
      "content",
      "width=device-width, initial-scale=1, minimum-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover",
    );
}

/**
 * Calls `callback` each time the user comes back: the app returning to the foreground, or the
 * website's tab becoming visible again. Returns a function that stops listening.
 */
export function onAppForeground(callback: () => void): () => void {
  if (isNative) {
    const listener = App.addListener("resume", callback);
    return () => void listener.then((handle) => handle.remove());
  }
  const onVisible = () => document.visibilityState === "visible" && callback();
  document.addEventListener("visibilitychange", onVisible);
  return () => document.removeEventListener("visibilitychange", onVisible);
}

export class PositionError extends Error {
  constructor(readonly denied: boolean) {
    super(denied ? "Location access is off." : "Couldn't get your location.");
  }
}

type PositionOptions = { highAccuracy?: boolean; timeout?: number; maximumAge?: number };

// The last position found, and the request still waiting for one. The location nudge, the
// trip plan and the location picker all ask; they share one answer instead of each waiting
// for the phone's GPS.
let lastFix: { position: Coordinates; at: number } | null = null;
let pending: Promise<Coordinates> | null = null;

/**
 * The user's position: the native location service in the app, the browser's on the
 * website. A position found less than `maximumAge` ago is reused at once.
 */
export function currentPosition(options: PositionOptions = {}): Promise<Coordinates> {
  const maximumAge = options.maximumAge ?? 5 * 60 * 1000;
  if (lastFix && Date.now() - lastFix.at <= maximumAge) return Promise.resolve(lastFix.position);
  if (!pending) {
    pending = askForPosition(options)
      .then((position) => {
        lastFix = { position, at: Date.now() };
        return position;
      })
      .finally(() => {
        pending = null;
      });
  }
  return pending;
}

/** Find the position now, so the screens that need it don't wait. Never prompts: only
 * when location access was already allowed. */
export function warmUpLocation() {
  locationAllowed()
    .then((allowed) => (allowed ? currentPosition() : null))
    .catch(() => {});
}

async function askForPosition({
  highAccuracy = false,
  timeout = 8000,
  maximumAge = 5 * 60 * 1000,
}: PositionOptions): Promise<Coordinates> {
  if (isNative) {
    try {
      // iOS can wait forever without a GPS fix (indoors, or a simulator with no location),
      // ignoring `timeout`; every later caller shares this request, so give up ourselves and
      // let the screen fall back to the location picked in the header.
      let timer: ReturnType<typeof setTimeout> | undefined;
      const position = await Promise.race([
        Geolocation.getCurrentPosition({ enableHighAccuracy: highAccuracy, timeout, maximumAge }),
        new Promise<never>((_, reject) => {
          timer = setTimeout(() => reject(new Error("timed out")), timeout + 2000);
        }),
      ]).finally(() => clearTimeout(timer));
      return { lat: position.coords.latitude, lng: position.coords.longitude };
    } catch (error) {
      const message = error instanceof Error ? error.message.toLowerCase() : "";
      throw new PositionError(message.includes("denied") || message.includes("permission"));
    }
  }
  if (!navigator.geolocation) throw new PositionError(false);
  return new Promise((resolve, reject) =>
    navigator.geolocation.getCurrentPosition(
      (position) => resolve({ lat: position.coords.latitude, lng: position.coords.longitude }),
      (error) => reject(new PositionError(error.code === error.PERMISSION_DENIED)),
      { enableHighAccuracy: highAccuracy, timeout, maximumAge },
    ),
  );
}

/** Whether location access was already allowed, so asking won't pop up a prompt. */
export async function locationAllowed(): Promise<boolean> {
  try {
    if (isNative) return (await Geolocation.checkPermissions()).location === "granted";
    if (!navigator.geolocation || !navigator.permissions) return false;
    return (await navigator.permissions.query({ name: "geolocation" })).state === "granted";
  } catch {
    return false;
  }
}
