import { useEffect, useRef, useState } from "react";
import { type Place, type SavedLocation, searchLocations } from "../lib/api";
import { placeLabel } from "../lib/utils";

type Props = {
  location: SavedLocation;
  onChange: (location: SavedLocation) => void;
};

export default function LocationPicker({ location, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [status, setStatus] = useState<"idle" | "loading" | "error">("idle");
  const wrapper = useRef<HTMLDivElement>(null);

  // Autocomplete (SerpApi Locations API: free, no search credits).
  useEffect(() => {
    if (!open || query.trim().length < 2) {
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
  }, [open, query]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  function choose(place: Place) {
    onChange({
      canonicalName: place.canonicalName,
      label: placeLabel(place.canonicalName),
      lat: place.lat,
      lng: place.lng,
    });
    setOpen(false);
    setQuery("");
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
          <label htmlFor="location-search">Shop near</label>
          <input
            id="location-search"
            type="search"
            autoFocus
            autoComplete="off"
            placeholder="City or ZIP code"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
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
        </div>
      )}
    </div>
  );
}
