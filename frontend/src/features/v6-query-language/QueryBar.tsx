/**
 * Accessible query input with live parse errors and a suggestion listbox.
 */

import { useId, useRef, useState, type KeyboardEvent } from "react";

import type { ParseError, Suggestion } from "./types";

export interface QueryBarProps {
  readonly value: string;
  readonly error?: ParseError | null;
  readonly suggestions?: readonly Suggestion[];
  readonly disabled?: boolean;
  readonly placeholder?: string;
  readonly onChange: (value: string) => void;
  readonly onSubmit: () => void;
  readonly onClear?: () => void;
  readonly onSuggestionAccept?: (suggestion: Suggestion) => void;
}

/** Render a caret line under the offending character of an expression. */
export function caretLine(value: string, position: number): string {
  const safe = Math.max(0, Math.min(position, value.length));
  return `${value.slice(0, safe)}\n${" ".repeat(safe)}^`;
}

export function QueryBar({
  value,
  error = null,
  suggestions = [],
  disabled = false,
  placeholder = 'tag = "web" AND score > 3',
  onChange,
  onSubmit,
  onClear,
  onSuggestionAccept,
}: QueryBarProps) {
  const inputId = useId();
  const errorId = useId();
  const hintId = useId();
  const listboxId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [active, setActive] = useState(0);
  const open = suggestions.length > 0 && !disabled;
  const activeIndex = open ? Math.min(active, suggestions.length - 1) : -1;

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>): void {
    if (event.key === "ArrowDown" && open) {
      event.preventDefault();
      setActive((current) => (current + 1) % suggestions.length);
      return;
    }
    if (event.key === "ArrowUp" && open) {
      event.preventDefault();
      setActive(
        (current) => (current - 1 + suggestions.length) % suggestions.length,
      );
      return;
    }
    if (event.key === "Enter") {
      const suggestion = suggestions[activeIndex];
      if (
        open &&
        suggestion !== undefined &&
        onSuggestionAccept !== undefined
      ) {
        event.preventDefault();
        onSuggestionAccept(suggestion);
        return;
      }
      event.preventDefault();
      onSubmit();
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      setActive(0);
      if (onClear !== undefined) onClear();
      else onChange("");
      return;
    }
    if (event.key === "Home" && event.ctrlKey) {
      event.preventDefault();
      inputRef.current?.focus();
    }
  }

  return (
    <div className="ql-query-bar">
      <label className="ql-label" htmlFor={inputId}>
        Query
      </label>
      <div className="ql-input-row">
        <input
          ref={inputRef}
          id={inputId}
          className="ql-input"
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={open ? listboxId : undefined}
          aria-autocomplete="list"
          aria-activedescendant={
            open ? `${listboxId}-${activeIndex}` : undefined
          }
          aria-invalid={error !== null ? true : undefined}
          aria-describedby={error !== null ? `${errorId} ${hintId}` : hintId}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={value}
          disabled={disabled}
          onChange={(event) => {
            setActive(0);
            onChange(event.target.value);
          }}
          onKeyDown={handleKeyDown}
        />
        <button
          type="button"
          className="ql-button ql-button-primary"
          onClick={onSubmit}
          disabled={disabled}
        >
          Run
        </button>
        {onClear !== undefined && (
          <button
            type="button"
            className="ql-button"
            onClick={onClear}
            disabled={disabled || value.length === 0}
          >
            Clear
          </button>
        )}
      </div>
      <p id={hintId} className="ql-hint">
        Fields compare with =, !=, ~, &gt;, &lt;, &gt;=, &lt;= or IN. Combine
        with AND, OR, NOT and parentheses.
      </p>
      {error !== null && (
        <div id={errorId} className="ql-error" role="alert">
          <span className="ql-error-code">{error.code}</span>
          <span className="ql-error-message">{error.message}</span>
          <pre className="ql-caret" aria-hidden="true">
            {caretLine(value, error.position)}
          </pre>
        </div>
      )}
      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label="Query suggestions"
          className="ql-suggestions"
        >
          {suggestions.map((suggestion, index) => (
            <li
              key={`${suggestion.kind}:${suggestion.field}:${suggestion.value ?? ""}`}
              id={`${listboxId}-${index}`}
              role="option"
              aria-selected={index === activeIndex}
              className={
                index === activeIndex
                  ? "ql-suggestion ql-suggestion-active"
                  : "ql-suggestion"
              }
              onMouseDown={(event) => {
                event.preventDefault();
                onSuggestionAccept?.(suggestion);
              }}
              onMouseEnter={() => setActive(index)}
            >
              <span className="ql-suggestion-label">{suggestion.label}</span>
              <span className="ql-suggestion-kind">{suggestion.kind}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
