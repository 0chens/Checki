import { useState } from "react";
import SearchBox from "../components/searchBox";
import type { ListItem, Product, SavedLocation } from "../lib/api";
import { CATEGORY_WORD, usePreferences } from "../lib/preferences";
import { money, timeAgo } from "../lib/utils";
import type { SearchState } from "./base";

type Props = {
  location: SavedLocation;
  items: ListItem[];
  search: SearchState;
  recentSearches: string[];
  onClearRecent: () => void;
  onSearch: (query: string) => void;
  onToggleProduct: (product: Product, query: string) => void;
  onUpdateItem: (id: string, changes: Partial<ListItem>) => void;
  onRemoveItem: (id: string) => void;
  onClearList: () => void;
};

const SUGGESTIONS = ["Large eggs dozen", "Whole milk half gallon", "Sliced bread", "Bananas"];

export default function GroceryListPage({
  location,
  items,
  search,
  recentSearches,
  onClearRecent,
  onSearch,
  onToggleProduct,
  onUpdateItem,
  onRemoveItem,
  onClearList,
}: Props) {
  const [draft, setDraft] = useState(search.query);
  const categories = usePreferences()?.preferredCategories ?? [];
  // The selected category stays on until it is tapped again, so "apple" searches for "apple fruit".
  const [category, setCategory] = useState<string | null>(null);

  function searchIn(selected: string | null, text: string) {
    const word = selected ? CATEGORY_WORD[selected] : "";
    const query = word && !text.toLowerCase().includes(word) ? `${text} ${word}`.trim() : text;
    onSearch(query);
  }
  const selectedIds = new Set(items.map((item) => item.id));
  const data = search.status === "done" || search.status === "loading" ? search.data : undefined;
  const estimate = items.reduce((sum, item) => sum + item.price * item.quantity, 0);

  function searchFor(text: string) {
    setDraft(text);
    onSearch(text);
  }

  return (
    <div className="list-layout">
      <section className="search-panel" aria-labelledby="search-title">
        <h2 id="search-title" className="visually-hidden">Search products</h2>
        <SearchBox
          value={draft}
          onChange={setDraft}
          onSearch={(text) => searchIn(category, text)}
          recentSearches={recentSearches}
          onClearRecent={onClearRecent}
          busy={search.status === "loading"}
        />
        {categories.length > 0 && (
          <div className="chips" aria-label="Your categories">
            {categories.map((name) => (
              <button
                key={name}
                type="button"
                className="chip"
                aria-pressed={category === name}
                style={category === name ? { background: "var(--navy)", color: "var(--cream)" } : undefined}
                onClick={() => {
                  const next = category === name ? null : name;
                  setCategory(next);
                  if (next) searchIn(next, draft);
                  else if (draft.trim()) onSearch(draft);
                }}
              >
                {name}
              </button>
            ))}
          </div>
        )}
        <p className="hint">Tip: include the brand and size for closer matches across stores.</p>

        {search.status === "idle" && (
          <div className="empty">
            <p>Search for something you need, then tap the products you want on your list.</p>
            <div className="chips">
              {SUGGESTIONS.map((text) => (
                <button key={text} type="button" className="chip" onClick={() => searchFor(text)}>
                  {text}
                </button>
              ))}
            </div>
          </div>
        )}

        {search.status === "error" && (
          <div className="notice error" role="alert">
            <p>{search.error}</p>
            <button type="button" onClick={() => onSearch(search.query)}>Try again ↺</button>
          </div>
        )}

        {search.status === "loading" && !data && (
          <div className="product-grid" aria-busy="true">
            {Array.from({ length: 8 }, (_, index) => (
              <div key={index} className="skeleton product-skeleton" />
            ))}
          </div>
        )}

        {data && (
          <>
            <div className="results-heading">
              <p role="status">
                {search.status === "loading"
                  ? `Searching for “${search.query}”…`
                  : `${data.products.length} products for “${data.query}” near ${location.label}`}
              </p>
              <span className="list-badge">Updated {timeAgo(data.fetchedAt)}</span>
            </div>
            {data.products.length === 0 && (
              <p className="empty">
                No stores near {location.label} carry this. Try fewer or different words.
              </p>
            )}
            <div className={`product-grid${search.status === "loading" ? " is-stale" : ""}`}>
              {data.products.map((product) => (
                <ProductCard
                  key={product.id}
                  product={product}
                  selected={selectedIds.has(product.id)}
                  onToggle={() => onToggleProduct(product, data.query)}
                />
              ))}
            </div>
          </>
        )}
      </section>

      <aside className="list-panel" id="your-list" aria-labelledby="list-title">
        <div className="section-heading">
          <h2 id="list-title">Your list</h2>
          {items.length > 0 && (
            <button type="button" onClick={onClearList}>Clear</button>
          )}
        </div>

        {items.length === 0 ? (
          <p className="list-empty">Nothing here yet. Tap a product to add it.</p>
        ) : (
          <>
            <ul className="list-items">
              {items.map((item) => (
                <li key={item.id} className="list-item">
                  {item.thumbnail ? (
                    <img src={item.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" />
                  ) : (
                    <span className="thumb-fallback" aria-hidden="true">🛒</span>
                  )}
                  <div>
                    <p className="list-item-title">{item.title}</p>
                    <div className="list-item-controls">
                      <span className="stepper">
                        <button
                          type="button"
                          aria-label={`Decrease quantity of ${item.title}`}
                          disabled={item.quantity <= 1}
                          onClick={() => onUpdateItem(item.id, { quantity: item.quantity - 1 })}
                        >
                          −
                        </button>
                        <span aria-label="Quantity">{item.quantity}</span>
                        <button
                          type="button"
                          aria-label={`Increase quantity of ${item.title}`}
                          disabled={item.quantity >= 99}
                          onClick={() => onUpdateItem(item.id, { quantity: item.quantity + 1 })}
                        >
                          +
                        </button>
                      </span>
                      <label className="check" title="Compare any listing that matches your search, not just this exact product">
                        <input
                          type="checkbox"
                          aria-label={`Any brand for ${item.title}`}
                          checked={item.anyBrand}
                          onChange={(event) => onUpdateItem(item.id, { anyBrand: event.target.checked })}
                        />
                        Any brand
                      </label>
                      <button
                        type="button"
                        className="remove"
                        aria-label={`Remove ${item.title}`}
                        onClick={() => onRemoveItem(item.id)}
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            <p className="list-total">
              {items.length} {items.length === 1 ? "item" : "items"} · about {money(estimate)} at the lowest listed prices
            </p>
          </>
        )}
        <a
          className={`primary block${items.length === 0 ? " is-disabled" : ""}`}
          href="#/compare"
          aria-disabled={items.length === 0}
          onClick={(event) => items.length === 0 && event.preventDefault()}
        >
          Compare stores →
        </a>
      </aside>

      {items.length > 0 && (
        <div className="mobile-cta">
          <button
            type="button"
            onClick={() => document.getElementById("your-list")?.scrollIntoView({ behavior: "smooth" })}
          >
            {items.length} {items.length === 1 ? "item" : "items"} on your list
          </button>
          <a className="primary" href="#/compare">Compare →</a>
        </div>
      )}
    </div>
  );
}

function ProductCard({ product, selected, onToggle }: { product: Product; selected: boolean; onToggle: () => void }) {
  const firstStore = product.offers[0]?.store;
  const stores = product.storeCount > 1 ? `${firstStore} + ${product.storeCount - 1} more` : firstStore;
  const price =
    product.minPrice === product.maxPrice
      ? money(product.minPrice)
      : `${money(product.minPrice)} – ${money(product.maxPrice)}`;

  return (
    <button type="button" className="product-card" aria-pressed={selected} onClick={onToggle}>
      {product.thumbnail ? (
        <img src={product.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" />
      ) : (
        <span className="thumb-fallback large" aria-hidden="true">🛒</span>
      )}
      <span className="product-title">{product.title}</span>
      <span className="product-price">{price}</span>
      <span className="product-meta">
        {stores}
        {product.nearby && <span className="nearby-tag">Nearby</span>}
      </span>
      <span className="add-pill">{selected ? "✓ On your list" : "+ Add to list"}</span>
    </button>
  );
}
