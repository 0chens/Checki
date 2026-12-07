import { type FormEvent, type KeyboardEvent, useId, useMemo, useState } from "react";
import { suggestGroceries } from "../lib/groceryTerms";
import { isNative } from "../lib/native";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSearch: (query: string) => void;
  recentSearches: string[];
  onClearRecent: () => void;
  busy: boolean;
};

/** Grocery search input with autocomplete (ARIA combobox + listbox). */
export default function SearchBox({ value, onChange, onSearch, recentSearches, onClearRecent, busy }: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const listId = useId();

  const suggestions = useMemo(() => suggestGroceries(value, recentSearches), [value, recentSearches]);
  const showList = open && suggestions.length > 0;
  const showingRecent = value.trim() === "" && suggestions.length > 0;

  function close() {
    setOpen(false);
    setActive(-1);
  }

  // In the app, a search closes the keyboard (which also brings back the tab bar) so the results
  // have the screen. The website keeps focus in the box for the next search.
  function closeKeyboard() {
    if (isNative && document.activeElement instanceof HTMLElement) document.activeElement.blur();
  }

  function choose(text: string) {
    onChange(text);
    close();
    closeKeyboard();
    onSearch(text);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    close();
    closeKeyboard();
    onSearch(value);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (suggestions.length === 0) return;
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setOpen(true);
      setActive((index) => {
        if (!showList) return step === 1 ? 0 : suggestions.length - 1;
        return (index + step + suggestions.length) % suggestions.length;
      });
    } else if (event.key === "Enter" && showList && active >= 0) {
      event.preventDefault();
      choose(suggestions[active].text);
    } else if (event.key === "Escape" && showList) {
      event.preventDefault(); // close the list instead of clearing the input
      close();
    }
  }

  return (
    <form className="search-bar" role="search" onSubmit={submit}>
      <div className="search-field">
        <input
          type="search"
          role="combobox"
          aria-label="Search groceries"
          aria-autocomplete="list"
          aria-expanded={showList}
          aria-controls={listId}
          aria-activedescendant={showList && active >= 0 ? `${listId}-${active}` : undefined}
          autoComplete="off"
          placeholder="Search groceries, e.g. horizon organic whole milk"
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onBlur={close}
          onKeyDown={onKeyDown}
        />
        <div className="suggestions-popup" hidden={!showList}>
          {showingRecent && (
            <div className="suggestions-head">
              <span>Recent searches</span>
              <button
                type="button"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  onClearRecent();
                  close();
                }}
              >
                Clear
              </button>
            </div>
          )}
          <ul
            id={listId}
            role="listbox"
            className="suggestions"
            aria-label={showingRecent ? "Recent searches" : "Suggestions"}
          >
            {suggestions.map((suggestion, index) => (
              <li
                key={`${suggestion.kind}-${suggestion.text}`}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={index === active}
                aria-label={`${suggestion.text}, ${suggestion.kind === "recent" ? "recent search" : suggestion.category}`}
                className="suggestion"
                // Keep focus in the input so the click lands.
                onMouseDown={(event) => event.preventDefault()}
                onMouseMove={() => setActive(index)}
                onClick={() => choose(suggestion.text)}
              >
                <span className="suggestion-icon" aria-hidden="true">
                  {suggestion.kind === "recent" ? "↺" : "⌕"}
                </span>
                <span className="suggestion-text">
                  <Highlight text={suggestion.text} query={value} />
                </span>
                <span className="suggestion-meta">
                  {suggestion.kind === "recent" ? "Recent" : suggestion.category}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <button className="primary" type="submit" disabled={value.trim().length < 2 || busy}>
        {busy ? "Searching…" : "Search"}
      </button>
    </form>
  );
}

/** Bold the parts of a suggestion that match what was typed. */
function Highlight({ text, query }: { text: string; query: string }) {
  const tokens = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return <>{text}</>;
  const escaped = tokens.map((token) => token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const parts = text.split(new RegExp(`(${escaped.join("|")})`, "gi"));
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? <mark key={index}>{part}</mark> : <span key={index}>{part}</span>,
      )}
    </>
  );
}
