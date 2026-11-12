import { useEffect, useState } from "react";
import {
  type CompareResponse,
  compareList,
  type ListItem,
  type SavedLocation,
  type StoreResult,
} from "../lib/api";
import { money, timeAgo } from "../lib/utils";

type SortOrder = "price" | "distance";

type CompareState =
  | { status: "loading"; data?: CompareResponse }
  | { status: "done"; data: CompareResponse }
  | { status: "error"; error: string; data?: CompareResponse };

const DEFAULT_MAX_DISTANCE = 10;
// The top of the distance slider means "any distance".
const DISTANCE_CEILING = 25;

type Props = {
  location: SavedLocation;
  items: ListItem[];
};

export default function ComparePage({ location, items }: Props) {
  const [state, setState] = useState<CompareState>({ status: "loading" });
  const [retry, setRetry] = useState(0);
  // figure out different constants as starting states
  const [maxPrice, setMaxPrice] = useState<number | null>(null); // null = no limit
  const [maxDistance, setMaxDistance] = useState(DEFAULT_MAX_DISTANCE);
  const [sortOrder, setSortOrder] = useState<SortOrder>("price");
  const [fullListOnly, setFullListOnly] = useState(false);
  const [includeOnline, setIncludeOnline] = useState(false);

  // Refetch only when something the backend uses changes.
  const requestKey = JSON.stringify([
    location.canonicalName,
    items.map((item) => [item.id, item.quantity, item.anyBrand]),
  ]);

  useEffect(() => {
    if (items.length === 0) return;
    const controller = new AbortController();
    setState((previous) => ({ status: "loading", data: previous.data }));
    compareList(location, items, controller.signal)
      .then((data) => setState({ status: "done", data }))
      .catch((error: Error) => {
        if (!controller.signal.aborted) {
          setState((previous) => ({ status: "error", error: error.message, data: previous.data }));
        }
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey, retry]);

  function resetFilters() {
    setMaxPrice(null);
    setMaxDistance(DEFAULT_MAX_DISTANCE);
    setSortOrder("price");
    setFullListOnly(false);
    setIncludeOnline(false);
  }

  if (items.length === 0) {
    return (
      <div className="empty">
        <p>Your grocery list is empty. Add a few products first, then come back to compare stores.</p>
        <a className="primary" href="#/list">← Build your list</a>
      </div>
    );
  }

  const data = state.data;
  const stores = data?.stores ?? [];
  const priceCeiling = Math.max(10, Math.ceil(Math.max(0, ...stores.map((store) => store.total))));
  const priceLimit = maxPrice === null ? priceCeiling : Math.min(maxPrice, priceCeiling);
  const anyDistance = maxDistance >= DISTANCE_CEILING;

  const visibleStores = stores.filter(
    (store) =>
      store.total <= priceLimit &&
      (store.kind === "online"
        ? includeOnline
        : anyDistance || store.distance === null || store.distance <= maxDistance) &&
      (!fullListOnly || store.itemsFound === store.itemsTotal),
  );

  const distanceOf = (store: StoreResult) => store.distance ?? Infinity;
  const byPriority = (a: StoreResult, b: StoreResult) =>
    sortOrder === "price"
      ? a.total - b.total || distanceOf(a) - distanceOf(b)
      : distanceOf(a) - distanceOf(b) || a.total - b.total;

  const fullStores = visibleStores.filter((store) => store.itemsFound === store.itemsTotal).sort(byPriority);
  const partialStores = visibleStores
    .filter((store) => store.itemsFound < store.itemsTotal)
    .sort((a, b) => b.itemsFound - a.itemsFound || byPriority(a, b));

  const cheapest = fullStores.reduce<StoreResult | null>((best, s) => (!best || s.total < best.total ? s : best), null);
  const closest = fullStores.reduce<StoreResult | null>(
    (best, s) => (s.distance !== null && (!best || s.distance < distanceOf(best)) ? s : best),
    null,
  );
  const badgesFor = (store: StoreResult) =>
    [store === cheapest && "Lowest price", store === closest && "Closest"].filter(Boolean) as string[];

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
          <label className="checkbox-row">
            <input type="checkbox" checked={includeOnline} onChange={(event) => setIncludeOnline(event.target.checked)} />
            Include online-only sellers
          </label>
          <label className="sort-label" htmlFor="sort">Sort order</label>
          <select id="sort" value={sortOrder} onChange={(event) => setSortOrder(event.target.value as SortOrder)}>
            <option value="price">Price: low to high</option>
            <option value="distance">Distance: nearest first</option>
          </select>
        </section>
      </form>

      <section className="results" aria-labelledby="results-title" aria-busy={state.status === "loading"}>
        <div className="results-heading">
          <div>
            <h2 id="results-title">Compare nearby stores</h2>
            <p role="status">
              {state.status === "loading"
                ? `Checking prices near ${location.label}…`
                : `${visibleStores.length} ${visibleStores.length === 1 ? "store matches" : "stores match"} your filters`}
            </p>
          </div>
          <a className="list-badge" href="#/list">{items.length}-item list · Edit</a>
        </div>

        {state.status === "error" && (
          <div className="notice error" role="alert">
            <p>{state.error}</p>
            <button type="button" onClick={() => setRetry((count) => count + 1)}>Try again ↺</button>
          </div>
        )}

        {state.status === "loading" && !data && (
          <div className="store-list">
            {[0, 1, 2].map((index) => <div key={index} className="skeleton store-skeleton" />)}
          </div>
        )}

        {data && (
          <div className={state.status === "loading" ? "is-stale" : undefined}>
            {data.warnings.map((warning) => (
              <p key={warning} className="notice">{warning}</p>
            ))}

            {fullStores.length > 0 && (
              <>
                <h3 className="group-title">Has your whole list</h3>
                <div className="store-list">
                  {fullStores.map((store) => (
                    <StoreCard key={store.name} store={store} badges={badgesFor(store)} itemTitles={itemTitles} />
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
                    <StoreCard key={store.name} store={store} badges={[]} itemTitles={itemTitles} />
                  ))}
                </div>
              </>
            )}

            {visibleStores.length === 0 && (
              <p className="empty">
                No stores match these filters. Try increasing your budget or distance
                {includeOnline ? "" : ", or include online-only sellers"}.
              </p>
            )}
          </div>
        )}

        <footer>
          Live prices from Google Shopping via SerpApi{data ? `, updated ${timeAgo(data.fetchedAt)}` : ""}.
          Distances come from Google's “nearby” listings or Google Maps, and drive times are estimates.
          Products are matched by name, so double-check items marked “similar”.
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
    store.kind === "online"
      ? "Online seller"
      : store.driveMinutes !== null
        ? `${store.driveMinutes} min estimated drive`
        : "Nearby · distance unknown";

  return (
    <article className="store-card">
      <div className="store-heading">
        <span className="store-icon" aria-hidden="true">{store.kind === "local" ? "⌂" : "↗"}</span>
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
            {store.distance !== null ? (
              <>{store.distance} <span>mi</span></>
            ) : (
              <span>{store.kind === "online" ? "Ships / delivers" : "Nearby"}</span>
            )}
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
