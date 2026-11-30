import type { ListItem, SavedLocation, StoreResult } from "../lib/api";
import {
  arrangeStores,
  type CompareFilters,
  type CompareState,
  DISTANCE_CEILING,
  type SortOrder,
} from "../lib/comparison";
import { filtersFrom, isPreferredStore, usePreferences } from "../lib/preferences";
import { money, timeAgo } from "../lib/utils";

type Props = {
  location: SavedLocation;
  items: ListItem[];
  // Fetched in base.tsx so the store map shows these same stores.
  comparison: CompareState;
  onRetry: () => void;
  filters: CompareFilters;
  onFiltersChange: (filters: CompareFilters) => void;
};

export default function ComparePage({ location, items, comparison: state, onRetry, filters, onFiltersChange }: Props) {
  const { maxPrice, maxDistance, sortOrder, fullListOnly } = filters;
  const update = (changes: Partial<CompareFilters>) => onFiltersChange({ ...filters, ...changes });
  const setMaxPrice = (value: number | null) => update({ maxPrice: value });
  const setMaxDistance = (value: number) => update({ maxDistance: value });
  const setSortOrder = (value: SortOrder) => update({ sortOrder: value });
  const setFullListOnly = (value: boolean) => update({ fullListOnly: value });

  const preferences = usePreferences();
  const yourStore = (store: StoreResult) => (isPreferredStore(preferences, store.name) ? ["Your store"] : []);

  function resetFilters() {
    onFiltersChange(filtersFrom(preferences));
  }

  if (items.length === 0) {
    return (
      <div className="empty">
        <p>Your grocery list is empty. Add a few products first, then come back to compare stores.</p>
        <a className="primary" href="#/list">← Build your list</a>
      </div>
    );
  }

  const data = "data" in state ? state.data : undefined;
  const loading = state.status === "loading" || state.status === "idle";
  const stores = data?.stores ?? [];
  const { priceCeiling, priceLimit, anyDistance, visibleStores, fullStores, partialStores, badgesFor } =
    arrangeStores(stores, filters);

  const itemTitles = new Map(items.map((item) => [item.id, item.title]));
  const anyBrandOff = items.some((item) => !item.anyBrand);

  return (
    <div className="compare-layout">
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
            <output htmlFor="price">{maxPrice === null ? "Any" : money(priceLimit)}</output>
          </div>
          <input
            type="range"
            id="price"
            min="0"
            max={priceCeiling}
            step="1"
            value={priceLimit}
            onChange={(event) => {
              const value = Number(event.target.value);
              setMaxPrice(value >= priceCeiling ? null : value);
            }}
          />
          <div className="range-heading">
            <label htmlFor="distance">Maximum distance</label>
            <output htmlFor="distance">{anyDistance ? "Any distance" : `${maxDistance} miles`}</output>
          </div>
          <input
            type="range"
            id="distance"
            min="0"
            max={DISTANCE_CEILING}
            step="0.5"
            value={maxDistance}
            onChange={(event) => setMaxDistance(Number(event.target.value))}
          />
          <label className="checkbox-row">
            <input type="checkbox" checked={fullListOnly} onChange={(event) => setFullListOnly(event.target.checked)} />
            Only stores with my whole list
          </label>
          <label className="sort-label" htmlFor="sort">Sort order</label>
          <select id="sort" value={sortOrder} onChange={(event) => setSortOrder(event.target.value as SortOrder)}>
            <option value="price">Price: low to high</option>
            <option value="distance">Distance: nearest first</option>
          </select>
        </section>
      </form>

      <section className="results" aria-labelledby="results-title" aria-busy={loading}>
        <div className="results-heading">
          <div>
            <h2 id="results-title">Compare nearby stores</h2>
            <p role="status">
              {loading
                ? `Checking prices near ${location.label}…`
                : `${visibleStores.length} ${visibleStores.length === 1 ? "store matches" : "stores match"} your filters`}
            </p>
          </div>
          <a className="list-badge" href="#/list">{items.length}-item list · Edit</a>
        </div>

        {state.status === "error" && (
          <div className="notice error" role="alert">
            <p>{state.error}</p>
            <button type="button" onClick={onRetry}>Try again ↺</button>
          </div>
        )}

        {loading && !data && (
          <div className="store-list">
            {[0, 1, 2].map((index) => <div key={index} className="skeleton store-skeleton" />)}
          </div>
        )}

        {data && (
          <div className={loading ? "is-stale" : undefined}>
            {data.warnings.map((warning) => (
              <p key={warning} className="notice">{warning}</p>
            ))}

            {fullStores.length > 0 && (
              <>
                <h3 className="group-title">Has your whole list</h3>
                <div className="store-list">
                  {fullStores.map((store) => (
                    <StoreCard key={store.name} store={store} badges={[...yourStore(store), ...badgesFor(store)]} itemTitles={itemTitles} />
                  ))}
                </div>
              </>
            )}

            {fullStores.length === 0 && visibleStores.length > 0 && (
              <p className="notice">
                No single store {fullListOnly ? "within your filters " : ""}has everything on your list.
                {anyBrandOff && (
                  <> Turn on <strong>Any brand</strong> for items on <a href="#/list">your list</a> to match more stores.</>
                )}
              </p>
            )}

            {partialStores.length > 0 && (
              <>
                <h3 className="group-title">Missing some items</h3>
                <div className="store-list">
                  {partialStores.map((store) => (
                    <StoreCard key={store.name} store={store} badges={yourStore(store)} itemTitles={itemTitles} />
                  ))}
                </div>
              </>
            )}

            {visibleStores.length === 0 && (
              <p className="empty">
                {stores.length === 0
                  ? "No nearby stores carry anything on your list. Try turning on Any brand for your items, or searching with fewer words."
                  : "No stores match these filters. Try increasing your budget or distance."}
              </p>
            )}
          </div>
        )}

        <footer>
          Live prices from Google Shopping via SerpApi{data ? `, updated ${timeAgo(data.fetchedAt)}` : ""}.
          Only stores you can walk into are shown: grocery, convenience, pharmacy and big-box stores.
          Online-only sellers and delivery apps are left out.
          Distances come from Google's “nearby” listings or Google Maps, and drive times are estimates.
          Products are matched by name, so double-check items marked “similar”.
          The <a href="#/map">store map</a> shows these same stores.
        </footer>
      </section>
    </div>
  );
}

function StoreCard({
  store,
  badges,
  itemTitles,
}: {
  store: StoreResult;
  badges: string[];
  itemTitles: Map<string, string>;
}) {
  const complete = store.itemsFound === store.itemsTotal;
  const travel =
    store.driveMinutes !== null ? `${store.driveMinutes} min estimated drive` : "Nearby · distance unknown";

  return (
    <article className="store-card">
      <div className="store-heading">
        <span className="store-icon" aria-hidden="true">⌂</span>
        <div>
          <h3>
            {store.name}
            {badges.map((badge) => <span key={badge} className="best">{badge}</span>)}
          </h3>
          <p>{store.itemsFound} / {store.itemsTotal} items available · {travel}</p>
          {store.address && <p className="address">{store.address}</p>}
        </div>
      </div>
      <dl>
        <div>
          <dt>{complete ? "Grocery total" : `Total for ${store.itemsFound} ${store.itemsFound === 1 ? "item" : "items"}`}</dt>
          <dd>{money(store.total)}</dd>
        </div>
        <div>
          <dt>Distance</dt>
          <dd>
            {store.distance !== null ? <>{store.distance} <span>mi</span></> : <span>Nearby</span>}
          </dd>
        </div>
      </dl>
      {store.missing.length > 0 && (
        <p className="missing">
          Not found here: {store.missing.map((id) => itemTitles.get(id) ?? "Unknown item").join(" · ")}
        </p>
      )}
      <details className="store-items">
        <summary>See items</summary>
        <ul>
          {store.lines.map((line) => (
            <li className="line" key={line.itemId}>
              <span>
                {line.link ? (
                  <a href={line.link} target="_blank" rel="noreferrer">{line.title}</a>
                ) : (
                  line.title
                )}
                {line.match === "similar" && <span className="similar-tag">similar</span>}
                {line.unitPrice && <small> · {line.unitPrice}</small>}
              </span>
              <span className="line-price">
                {line.quantity > 1 && `${line.quantity} × ${money(line.price)} = `}
                {money(line.lineTotal)}
              </span>
            </li>
          ))}
        </ul>
      </details>
    </article>
  );
}
