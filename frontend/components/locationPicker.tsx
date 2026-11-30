import { useEffect, useRef, useState } from "react";
import { locationFromAddress, locationHere, type Place, type SavedLocation, searchLocations } from "../lib/api";
import { placeLabel } from "../lib/utils";

type Props = {
  location: SavedLocation;
  onChange: (location: SavedLocation) => void;
};

// "100 Cambridge St", "12B Main Street": a house number, then a street.
const STREET_ADDRESS = /^\d+[a-z]?\s+[a-z]/i;

export default function LocationPicker({ location, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [status, setStatus] = useState<"idle" | "loading" | "error">("idle");
  // Looking up the current position or a typed address.
  const [lookup, setLookup] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });
  const wrapper = useRef<HTMLDivElement>(null);
  const typedAddress = STREET_ADDRESS.test(query.trim());

  // Autocomplete (SerpApi Locations API: free, no search credits).
  useEffect(() => {
    if (!open || query.trim().length < 2 || typedAddress) {
      setPlaces([]);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setStatus("loading");
      searchLocations(query.trim(), controller.signal)
        .then((results) => {
          // Shopping searches run with gl=us, so only offer US places.
          setPlaces(results.filter((place) => place.countryCode === "US"));
          setStatus("idle");
        })
        .catch(() => {
          if (!controller.signal.aborted) setStatus("error");
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, query, typedAddress]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  function done(next: SavedLocation) {
    onChange(next);
    setOpen(false);
    setQuery("");
    setLookup({ busy: false, error: null });
  }

  function choose(place: Place) {
    done({
      canonicalName: place.canonicalName,
      label: placeLabel(place.canonicalName),
      lat: place.lat,
      lng: place.lng,
    });
  }

  function fail(error: string) {
    setLookup({ busy: false, error });
  }

  function useAddress() {
    setLookup({ busy: true, error: null });
    locationFromAddress(query.trim())
      .then(done)
      .catch((error: Error) => fail(error.message));
  }

  function useCurrentLocation() {
    if (!navigator.geolocation) {
      fail("This browser can't share your location. Type your address instead.");
      return;
    }
    setLookup({ busy: true, error: null });
    navigator.geolocation.getCurrentPosition(
      (position) =>
        locationHere({ lat: position.coords.latitude, lng: position.coords.longitude })
          .then(done)
          .catch((error: Error) => fail(error.message)),
      (error) =>
        fail(
          error.code === error.PERMISSION_DENIED
            ? "Location access is off. Allow it for this site, or type your address."
            : "Couldn't get your location. Try again, or type your address.",
        ),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 },
    );
  }

  return (
    <div className="location-picker" ref={wrapper}>
      <button
        type="button"
        className="location-button"
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((value) => !value)}
      >
        ◎ &nbsp;{location.label} <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div
          className="location-popover"
          role="dialog"
          aria-label="Change location"
          onKeyDown={(event) => event.key === "Escape" && setOpen(false)}
        >
          <button type="button" className="current-location" disabled={lookup.busy} onClick={useCurrentLocation}>
            ⌖ Use my current location
          </button>
          <label htmlFor="location-search">Or shop near</label>
          <input
            id="location-search"
            type="search"
            autoFocus
            autoComplete="off"
            placeholder="Street address, city or ZIP code"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setLookup((previous) => ({ ...previous, error: null }));
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && typedAddress && !lookup.busy) useAddress();
            }}
          />
          {lookup.busy && <p className="popover-note" role="status">Finding that location…</p>}
          {lookup.error && <p className="popover-note error-note" role="alert">{lookup.error}</p>}
          {typedAddress ? (
            <ul className="location-options">
              <li>
                <button type="button" disabled={lookup.busy} onClick={useAddress}>
                  Shop near “{query.trim()}”<span>Address</span>
                </button>
              </li>
            </ul>
          ) : (
            <>
              {status === "loading" && <p className="popover-note">Searching…</p>}
              {status === "error" && <p className="popover-note">Couldn't load locations.</p>}
              {status === "idle" && query.trim().length >= 2 && places.length === 0 && (
                <p className="popover-note">No US locations match.</p>
              )}
              {places.length > 0 && (
                <ul className="location-options">
                  {places.map((place) => (
                    <li key={place.canonicalName}>
                      <button type="button" onClick={() => choose(place)}>
                        {placeLabel(place.canonicalName)}
                        {place.targetType && <span>{place.targetType}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
