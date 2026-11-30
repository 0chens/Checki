import { useState } from "react";
import type { ListItem, OtherStore, SavedLocation, StoreLine, StoreResult } from "../lib/api";
import {
  arrangeStores,
  type CompareFilters,
  type CompareState,
  DISTANCE_CEILING,
  type SortOrder,
} from "../lib/comparison";
import { filtersFrom, isPreferredStore, usePreferences } from "../lib/preferences";
import type { StoreCheckState, StoreChecks } from "../lib/storeChecks";
import LocationNudge from "../components/locationNudge";
import { money, timeAgo } from "../lib/utils";

type Props = {
  location: SavedLocation;
  onLocationChange: (location: SavedLocation) => void;
  items: ListItem[];
  // Fetched in base.tsx so the store map shows these same stores.
  comparison: CompareState;
  onRetry: () => void;
  filters: CompareFilters;
  onFiltersChange: (filters: CompareFilters) => void;
  storeChecks: StoreChecks;
};

// Nearby stores without prices shown before "Show more" (nearest first).
const OTHER_STORES_SHOWN = 8;

const STOCK_LABELS: Record<NonNullable<StoreLine["stock"]>, string> = {
  in_stock: "In stock",
  low_stock: "Low stock",
  unknown: "On store's site",
};

export default function ComparePage({
  location,
  onLocationChange,
  items,
  comparison: state,
  onRetry,
  filters,
  onFiltersChange,
  storeChecks,
}: Props) {
  const { maxPrice, maxDistance, sortOrder, fullListOnly } = filters;
  const [showAllOthers, setShowAllOthers] = useState(false);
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
  // Nearby stores Google Shopping has no prices from, within the distance filter.
  const otherStores = (data?.otherStores ?? []).filter(
    (store) => anyDistance || store.distance === null || store.distance <= maxDistance,
  );
  const shownOthers = showAllOthers ? otherStores : otherStores.slice(0, OTHER_STORES_SHOWN);
  const card = (store: StoreResult, badges: string[]) => (
    <StoreCard
      key={store.name}
      store={store}
      badges={badges}
      itemTitles={itemTitles}
      check={storeChecks.checks[store.name]}
      canCheck={storeChecks.available}
      onCheck={() => storeChecks.start(store)}
    />
  );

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

        <LocationNudge location={location} onChange={onLocationChange} />

        {data && visibleStores.length > 0 && (
          <a className="primary build-plan" href="#/trip">
            Build trip plan →
          </a>
        )}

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
                  {fullStores.map((store) => card(store, [...yourStore(store), ...badgesFor(store)]))}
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
                <div className="store-list">{partialStores.map((store) => card(store, yourStore(store)))}</div>
              </>
            )}

            {visibleStores.length === 0 && (
              <p className="empty">
                {stores.length === 0
                  ? "No nearby stores carry anything on your list. Try turning on Any brand for your items, or searching with fewer words."
                  : "No stores match these filters. Try increasing your budget or distance."}
              </p>
            )}

            {otherStores.length > 0 && (
              <>
                <h3 className="group-title">Other grocery stores near you</h3>
                <p className="hint other-hint">
                  Google Shopping has no prices from these stores for your list.
                  {storeChecks.available && " Check a store's website to price your list there."}
                </p>
                <ul className="other-stores">
                  {shownOthers.map((store) => (
                    <OtherStoreRow
                      key={store.placeId}
                      store={store}
                      check={storeChecks.checks[store.name]}
                      canCheck={storeChecks.available && store.website !== null}
                      onCheck={() => storeChecks.start(store)}
                    />
                  ))}
                </ul>
                {otherStores.length > shownOthers.length && (
                  <button type="button" className="show-more" onClick={() => setShowAllOthers(true)}>
                    Show {otherStores.length - shownOthers.length} more nearby stores
                  </button>
                )}
              </>
            )}
          </div>
        )}

        <footer>
          Live prices from Google Shopping via SerpApi{data ? `, updated ${timeAgo(data.fetchedAt)}` : ""}.
          Only stores you can walk into are shown: grocery, convenience, pharmacy and big-box stores.
          Online-only sellers and delivery apps are left out. Nearby grocery stores come from Google Maps,
          including ones Google Shopping has no prices for.
          Distances come from Google's “nearby” listings or Google Maps, and drive times are estimates.
          Products are matched by name and size, so double-check items marked “similar”.
          A store checked on its own website shows that branch's price and stock for 6 hours.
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
  check,
  canCheck,
  onCheck,
}: {
  store: StoreResult;
  badges: string[];
  itemTitles: Map<string, string>;
  check: StoreCheckState | undefined;
  canCheck: boolean;
  onCheck: () => void;
}) {
  const complete = store.itemsFound === store.itemsTotal;
  const travel =
    store.driveMinutes !== null ? `${store.driveMinutes} min estimated drive` : "Nearby · distance unknown";
  const titles = (ids: string[]) => ids.map((id) => itemTitles.get(id) ?? "Unknown item").join(" · ");
  const outOfStock = new Set(store.websiteCheck?.outOfStock ?? []);
  const notFound = new Set(store.websiteCheck?.notFound ?? []);
  const notCarried = store.missing.filter((id) => !outOfStock.has(id));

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
      <WebsiteCheckRow store={store} check={check} canCheck={canCheck} onCheck={onCheck} />
      {outOfStock.size > 0 && <p className="missing">Out of stock at this store: {titles([...outOfStock])}</p>}
      {notCarried.length > 0 && <p className="missing">Not found here: {titles(notCarried)}</p>}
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
                {line.source === "store_website" && (
                  <span className={line.stock === "low_stock" ? "stock-tag low" : "stock-tag"}>
                    {STOCK_LABELS[line.stock ?? "unknown"]}
                  </span>
                )}
                {line.unitPrice && <small> · {line.unitPrice}</small>}
                {notFound.has(line.itemId) && store.websiteCheck && (
                  <small> · not confirmed on {store.websiteCheck.site}; price from Google Shopping</small>
                )}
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

/** When the store's own website was last checked, and the button to check it (a few minutes, costs credits). */
function WebsiteCheckRow({
  store,
  check,
  canCheck,
  onCheck,
}: {
  store: StoreResult;
  check: StoreCheckState | undefined;
  canCheck: boolean;
  onCheck: () => void;
}) {
  const checked = store.websiteCheck;
  const busy = check?.status === "starting" || check?.status === "running";
  if (!checked && !busy && !canCheck && check?.status !== "failed") return null;

  // Items checked in the last 6 hours are reused, so only the rest can be checked.
  const unchecked = checked ? checked.notChecked.length : store.itemsTotal;
  const site = check?.status === "running" && check.site ? check.site : "the store's website";
  return (
    <div className="site-check">
      {checked && (
        <p>
          <span className="stock-tag">✓ Checked on {checked.site}</span> {checked.branchName ?? "This branch"}
          {checked.branchAddress && `, ${checked.branchAddress}`} · {timeAgo(checked.checkedAt)}
        </p>
      )}
      {busy ? (
        <p role="status">Checking {site} for your list… this takes a few minutes.</p>
      ) : (
        canCheck &&
        unchecked > 0 && (
          <button type="button" onClick={onCheck}>
            {checked
              ? `Check ${unchecked} more ${unchecked === 1 ? "item" : "items"} on ${checked.site}`
              : "Check price and stock on the store's website"}
          </button>
        )
      )}
      {check?.status === "failed" && (
        <p className="missing" role="alert">
          {check.error}
        </p>
      )}
    </div>
  );
}

/** A nearby grocery store with no Google Shopping prices; checking its website prices the list there. */
function OtherStoreRow({
  store,
  check,
  canCheck,
  onCheck,
}: {
  store: OtherStore;
  check: StoreCheckState | undefined;
  canCheck: boolean;
  onCheck: () => void;
}) {
  const busy = check?.status === "starting" || check?.status === "running";
  const site = check?.status === "running" && check.site ? check.site : "its website";
  // Checked in the last 6 hours without finding anything in stock: only unchecked items are worth a new check.
  const checked = store.websiteCheck;
  const unchecked = checked?.notChecked.length;
  return (
    <li className="other-store">
      <div>
        <strong>{store.name}</strong>
        {store.distance !== null && <span> · {store.distance} mi</span>}
        {store.address && <p className="address">{store.address}</p>}
        {checked && (
          <p className="address">
            Checked on {checked.site} {timeAgo(checked.checkedAt)}: nothing on your list was in stock there.
          </p>
        )}
        {check?.status === "failed" && (
          <p className="missing" role="alert">
            {check.error}
          </p>
        )}
      </div>
      {busy ? (
        <p role="status" className="other-status">Checking {site}… a few minutes</p>
      ) : (
        canCheck &&
        unchecked !== 0 && (
          <button type="button" onClick={onCheck}>
            {unchecked ? `Check ${unchecked} more ${unchecked === 1 ? "item" : "items"}` : "Check its website"}
          </button>
        )
      )}
    </li>
  );
}
