import { useState } from "react";

type SortOrder = "price" | "distance";

const stores = [
  { name: "Star Market", price: 27.9, distance: 5.1, driveMinutes: 17 },
  { name: "Whole Foods", price: 29.75, distance: 3.8, driveMinutes: 12 },
  { name: "Stop & Shop", price: 32.4, distance: 1.2, driveMinutes: 5 },
  { name: "Target", price: 35.1, distance: 0.6, driveMinutes: 3 },
];

export default function Checki() {
  // figure out different constants as starting states 
  const [maxPrice, setMaxPrice] = useState(45);
  const [maxDistance, setMaxDistance] = useState(10);
  const [sortOrder, setSortOrder] = useState<SortOrder>("price");

  const visibleStores = stores
    .filter((store) => store.price <= maxPrice && store.distance <= maxDistance)
    .sort((a, b) => a[sortOrder] - b[sortOrder]);

  function resetFilters() {
    setMaxPrice(45);
    setMaxDistance(10);
    setSortOrder("price");
  }

  return (
    <main className="app">
      <header className="page-header">
        <div className="topbar">
            {/* Need to create page for cheki intro*/}
          <a className="logo" href="#" aria-label="Checki home">
            {/* Icon's drawing area */}
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
              {/* grocery cart drawing */}
              <path d="m8 4-4 7m12-7 4 7M2 11h20l-3 10H5L2 11Zm6 3 1 4m7-4-1 4M12 14v4" />
            </svg>
              checki<span>.</span>
          </a>
          {/* need to change from example to changeable location */}
          <span className="location">◎ &nbsp;Boston, MA · Example</span>
        </div>
        <h1>Find your best grocery store.</h1>
        <p>Compare your entire grocery list by price or distance.</p>
      </header>

      <div className="content">
        <form onSubmit={(event) => event.preventDefault()} onReset={resetFilters}>
          <fieldset className="priority">
            <legend>What matters most to you?</legend>
            <div className="segments">
              <label>
                <input type="radio" name="priority" value="price" checked={sortOrder === "price"} onChange={() => setSortOrder("price")} />
                <span>Lowest Price</span>
              </label>
              <label>
                <input type="radio" name="priority" value="distance" checked={sortOrder === "distance"} onChange={() => setSortOrder("distance")} />
                <span>Shortest Distance</span>
              </label>
            </div>
          </fieldset>

          <section className="refine" aria-labelledby="refine-title">
            <div className="section-heading">
              <h2 id="refine-title">Personalize your results</h2>
              <button type="reset">Reset ↺</button>
            </div>
            <div className="range-heading">
              <label htmlFor="price">Maximum total grocery price</label>
              <output htmlFor="price">${maxPrice}</output>
            </div>
            <input type="range" id="price" min="20" max="45" step="1" value={maxPrice} onChange={(event) => setMaxPrice(Number(event.target.value))} />
            <div className="range-heading">
              <label htmlFor="distance">Maximum distance</label>
              <output htmlFor="distance">{maxDistance} miles</output>
            </div>
            <input type="range" id="distance" min="0" max="10" step="0.1" value={maxDistance} onChange={(event) => setMaxDistance(Number(event.target.value))} />
            <label className="sort-label" htmlFor="sort">Sort order</label>
            <select id="sort" value={sortOrder} onChange={(event) => setSortOrder(event.target.value as SortOrder)}>
              <option value="price">Price: low to high</option>
              <option value="distance">Distance: nearest first</option>
            </select>
          </section>
        </form>

        <section className="results" aria-labelledby="results-title">
          <div className="results-heading">
            <div>
              <h2 id="results-title">Compare nearby stores</h2>
              <p role="status">{visibleStores.length} {visibleStores.length === 1 ? "store matches" : "stores match"} your filters</p>
            </div>
            <span className="list-badge">8-item sample list</span>
          </div>
          <div id="stores">
            {visibleStores.map((store) => (
              <article className="store-card" key={store.name}>
                <div className="store-heading">
                  <span className="store-icon" aria-hidden="true">⌂</span>
                  <div>
                    <h3>{store.name}{store.name === "Star Market" && <span className="best">Lowest price</span>}</h3>
                    <p>8 / 8 items available · {store.driveMinutes} min estimated drive</p>
                  </div>
                </div>
                <dl>
                  <div><dt>Grocery total</dt><dd>${store.price.toFixed(2)}</dd></div>
                  <div><dt>Distance</dt><dd>{store.distance} <span>mi</span></dd></div>
                </dl>
              </article>
            ))}
          </div>
          {visibleStores.length === 0 && (
            <p className="empty">No stores match these filters. Try increasing your budget or distance.</p>
          )}
        </section>
        <footer>All prices, distances, stock counts, and travel times are hypothetical for the UI demonstration.</footer>
      </div>
    </main>
  );
}
