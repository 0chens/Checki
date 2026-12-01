import { type FormEvent, useState } from "react";
import { DISTANCE_CEILING } from "../lib/comparison";
import { CATEGORIES, type Preferences, STORE_CHOICES } from "../lib/preferences";

type Props = {
  initial: Preferences;
  busy: boolean;
  error: string;
  onSave: (preferences: Preferences) => void;
  onSkip: () => void;
};

export default function PreferencesPage({ initial, busy, error, onSave, onSkip }: Props) {
  const [stores, setStores] = useState(initial.preferredStores);
  const [distance, setDistance] = useState(initial.maxDistanceMiles);
  const [priority, setPriority] = useState(initial.priority);
  const [budget, setBudget] = useState(initial.maxBudget === null ? "" : String(initial.maxBudget));

  const [search, setSearch] = useState("");
  const [categories, setCategories] = useState(initial.preferredCategories);

  function toggleStore(store: string) {
    setStores((current) => (current.includes(store) ? current.filter((name) => name !== store) : [...current, store]));
  }

  // The listed stores plus any the user typed in themselves, narrowed by the search box.
  const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
  const allStores = [...STORE_CHOICES, ...stores.filter((store) => !STORE_CHOICES.some((choice) => same(choice, store)))];
  const query = search.trim();
  const shownStores = allStores.filter((store) => store.toLowerCase().includes(query.toLowerCase()));
  const canAdd = query !== "" && !allStores.some((store) => same(store, query));

  function addStore() {
    setStores((current) => [...current, query]);
    setSearch("");
  }

  function toggleCategory(category: string) {
    setCategories((current) =>
      current.includes(category) ? current.filter((name) => name !== category) : [...current, category],
    );
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    onSave({
      preferredStores: stores,
      preferredCategories: categories,
      maxDistanceMiles: distance,
      priority,
      maxBudget: budget === "" ? null : Number(budget),
    });
  }

  return (
    <main className="app" style={{ maxWidth: 560 }}>
      <header className="page-header">
        <div className="topbar">
          <span className="logo">
            checki<span>.</span>
          </span>
        </div>
        <h1>Set your preferences.</h1>
        <p>We'll use them as your starting point when you compare stores. You can change them any time.</p>
      </header>
      <form className="content" onSubmit={handleSubmit}>
        <fieldset>
          <legend>Which stores do you like?</legend>
          <input
            type="search"
            aria-label="Search or add a store"
            placeholder="Search for a store, or type one to add it"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== "Enter") return;
              event.preventDefault();
              if (canAdd) addStore();
            }}
            style={{
              width: "100%",
              marginBottom: 10,
              border: "1px solid var(--teal)",
              borderRadius: 20,
              padding: "9px 14px",
              font: "inherit",
              background: "var(--paper)",
              color: "var(--navy)",
            }}
          />
          {shownStores.map((store) => (
            <label className="checkbox-row" key={store}>
              <input type="checkbox" checked={stores.includes(store)} onChange={() => toggleStore(store)} />
              {store}
            </label>
          ))}
          {canAdd && (
            <button type="button" onClick={addStore}>
              + Add “{query}” to my stores
            </button>
          )}
        </fieldset>

        <fieldset style={{ marginTop: 24 }}>
          <legend>What do you buy most?</legend>
          {CATEGORIES.map((category) => (
            <label className="checkbox-row" key={category}>
              <input type="checkbox" checked={categories.includes(category)} onChange={() => toggleCategory(category)} />
              {category}
            </label>
          ))}
        </fieldset>

        <fieldset style={{ marginTop: 24 }}>
          <legend>What matters most to you?</legend>
          <div className="segments">
            <label>
              <input type="radio" name="priority" checked={priority === "price"} onChange={() => setPriority("price")} />
              <span>Lowest price</span>
            </label>
            <label>
              <input type="radio" name="priority" checked={priority === "distance"} onChange={() => setPriority("distance")} />
              <span>Closest to me</span>
            </label>
          </div>
        </fieldset>

        <div style={{ marginTop: 24 }}>
          <div className="range-heading">
            <label htmlFor="distance">How far will you travel?</label>
            <output htmlFor="distance">{distance >= DISTANCE_CEILING ? "Any distance" : `${distance} miles`}</output>
          </div>
          <input
            type="range"
            id="distance"
            min="1"
            max={DISTANCE_CEILING}
            value={distance}
            onChange={(event) => setDistance(Number(event.target.value))}
          />
        </div>

        <label htmlFor="budget" className="sort-label">
          Most you want to spend on one grocery trip (optional)
        </label>
        <input
          id="budget"
          type="number"
          min="0"
          step="1"
          placeholder="No limit"
          value={budget}
          onChange={(event) => setBudget(event.target.value)}
          style={{
            width: "100%",
            border: "1px solid var(--teal)",
            borderRadius: 20,
            padding: "9px 14px",
            font: "inherit",
            background: "var(--paper)",
            color: "var(--navy)",
          }}
        />

        {error && <p role="alert" style={{ color: "var(--alert)" }}>{error}</p>}
        <div style={{ display: "flex", gap: 12, alignItems: "center", marginTop: 24 }}>
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Saving…" : "Save preferences"}
          </button>
          <button type="button" onClick={onSkip}>Skip for now</button>
        </div>
      </form>
    </main>
  );
}
