
import { useState } from "react";

const BEIGE = "#FAF7EF";
const GREEN = "#468189";
const DARK_GREEN = "#28575C";

const STORES = [
  "Walmart", "Target", "Costco", "Trader Joe's",
  "Whole Foods", "Aldi", "Kroger", "Safeway", "Stop & Shop"
];

export default function Onboarding() {
  const [stores, setStores] = useState([]);
  const [distance, setDistance] = useState(10);
  const [priceVsLocation, setPriceVsLocation] = useState(50);
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [saved, setSaved] = useState(false);

  function toggleStore(store) {
    setStores(stores.includes(store)
      ? stores.filter((s) => s !== store)
      : [...stores, store]);
    setSaved(false);
  }

  function save() {
    const prefs = { stores, distance, priceVsLocation, minPrice, maxPrice };
    localStorage.setItem("onboardingPreferences", JSON.stringify(prefs));
    setSaved(true);
  }

  const badRange = minPrice !== "" && maxPrice !== "" &&
    Number(minPrice) > Number(maxPrice);

  return (
    <div style={{
      background: BEIGE,
      color: DARK_GREEN,
      minHeight: "100vh",
      padding: "50px 20px",
      fontFamily: "Arial, sans-serif",
      textAlign: "center",
      accentColor: GREEN
    }}>
      <div style={{ maxWidth: 600, margin: "0 auto" }}>

        <h1 style={{ color: DARK_GREEN, fontSize: 36, lineHeight: 1.2 }}>
          Welcome! Let's personalize your grocery runs.
        </h1>

        <h2 style={{ marginTop: 40 }}>Which stores do you like?</h2>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 25 }}>
          {STORES.map((store) => {
            const selected = stores.includes(store);

            return (
              <label key={store} style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                padding: "12px 15px",
                border: `2px solid ${selected ? GREEN : "#C6D8D1"}`,
                borderRadius: 10,
                background: selected ? "#E1EFE7" : "#F3F3E8",
                color: DARK_GREEN,
                cursor: "pointer",
                fontSize: 16
              }}>
                <input
                  type="checkbox"
                  checked={selected}
                  onChange={() => toggleStore(store)}
                  style={{ position: "absolute", opacity: 0, width: 1, height: 1 }}
                />
                <span style={{
                  width: 22,
                  height: 22,
                  border: `2px solid ${GREEN}`,
                  borderRadius: 5,
                  background: selected ? GREEN : "transparent",
                  color: "#FAF7EF",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontWeight: "bold",
                  flexShrink: 0
                }}>
                  {selected ? "✓" : ""}
                </span>
                {store}
              </label>
            );
          })}
        </div>

        <h2 style={{ marginTop: 40 }}>
          How far will you travel? ({distance} miles)
        </h2>
        <input
          type="range"
          min="1"
          max="30"
          value={distance}
          onChange={(e) => setDistance(Number(e.target.value))}
          style={{ width: "80%", cursor: "pointer" }}
        />

        <h2 style={{ marginTop: 40 }}>Price or location?</h2>
        <input
          type="range"
          min="0"
          max="100"
          value={priceVsLocation}
          onChange={(e) => setPriceVsLocation(Number(e.target.value))}
          style={{ width: "80%", cursor: "pointer" }}
        />
        <div style={{
          display: "flex",
          justifyContent: "space-between",
          width: "80%",
          margin: "10px auto",
          color: GREEN
        }}>
          <span>Lowest price</span>
          <span>Closest to me</span>
        </div>

        <h2 style={{ marginTop: 40 }}>Weekly budget</h2>

        <div style={{ display: "flex", justifyContent: "center", gap: 12, alignItems: "center" }}>
          <input
            type="number"
            placeholder="Min $"
            value={minPrice}
            onChange={(e) => setMinPrice(e.target.value)}
            style={inputStyle}
          />
          <span>to</span>
          <input
            type="number"
            placeholder="Max $"
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            style={inputStyle}
          />
        </div>

        {badRange && <p style={{ color: "#B54D46" }}>Min can't be higher than max.</p>}

        <button
          onClick={save}
          disabled={badRange}
          style={{
            background: GREEN,
            color: BEIGE,
            border: "none",
            padding: "14px 40px",
            borderRadius: 10,
            fontSize: 18,
            cursor: badRange ? "not-allowed" : "pointer",
            marginTop: 30,
            opacity: badRange ? 0.5 : 1
          }}
        >
          Save Preferences
        </button>

        {saved && <p style={{ color: GREEN, fontWeight: "bold" }}>✓ Preferences saved!</p>}
      </div>
    </div>
  );
}

const inputStyle = {
  background: "#F3F3E8",
  color: "#28575C",
  border: "2px solid #B5D0C5",
  borderRadius: 8,
  padding: 12,
  width: "40%",
  minWidth: 0,
  fontSize: 16
};

