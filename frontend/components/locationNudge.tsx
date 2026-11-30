// Stores, branches and distances are all measured from the location in the header. When the
// browser says you're somewhere else, offer to switch the header to where you are, so the
// comparison finds the branches near you (the Fenway Target, not the downtown one).

import { useEffect, useState } from "react";
import { type Coordinates, DEFAULT_LOCATION, locationHere, type SavedLocation } from "../lib/api";
import { milesBetween } from "../lib/tripRoute";

// Farther than this from the header's location and the results are for somewhere else.
const NUDGE_MILES = 1;

type Props = {
  location: SavedLocation;
  onChange: (location: SavedLocation) => void;
  // Where the user is, if the page already knows (null = unknown). Left out, the nudge asks
  // the browser itself, but only when location access was already allowed (no prompt).
  here?: Coordinates | null;
};

export default function LocationNudge({ location, onChange, here: known }: Props) {
  const [asked, setAsked] = useState<Coordinates | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (known !== undefined || !navigator.geolocation || !navigator.permissions) return;
    let cancelled = false;
    navigator.permissions
      .query({ name: "geolocation" })
      .then((permission) => {
        if (permission.state !== "granted") return;
        navigator.geolocation.getCurrentPosition(
          (position) => !cancelled && setAsked({ lat: position.coords.latitude, lng: position.coords.longitude }),
          () => {},
          { timeout: 8000, maximumAge: 5 * 60 * 1000 },
        );
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [known]);

  const here = known === undefined ? asked : known;
  const center = { lat: location.lat ?? DEFAULT_LOCATION.lat!, lng: location.lng ?? DEFAULT_LOCATION.lng! };
  const away = here ? milesBetween(here, center) : 0;
  if (!here || away <= NUDGE_MILES || dismissed) return null;

  function useHere() {
    setBusy(true);
    setError(null);
    locationHere(here!)
      .then(onChange)
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false));
  }

  return (
    <div className="notice location-nudge" role="status">
      <p>
        Stores and distances are measured from <strong>{location.label}</strong>, {away.toFixed(1)} mi from where you
        are, so nearer branches may be missing.
      </p>
      <div className="nudge-actions">
        <button type="button" className="primary" disabled={busy} onClick={useHere}>
          {busy ? "Switching…" : "Use my current location"}
        </button>
        <button type="button" onClick={() => setDismissed(true)}>
          Not now
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
