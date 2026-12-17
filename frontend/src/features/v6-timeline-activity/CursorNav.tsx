import type { ReactElement } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { MAX_PAGE_LIMIT, type ActivityPage } from "./types";

export interface CursorNavProps {
  page: ActivityPage;
  limit: number;
  onNext: () => void;
  onPrevious: () => void;
  onLimit: (limit: number) => void;
}

const PAGE_SIZES: readonly number[] = [10, 25, 50, 100, 250, MAX_PAGE_LIMIT];

export function CursorNav({
  page,
  limit,
  onNext,
  onPrevious,
  onLimit,
}: CursorNavProps): ReactElement {
  const first = page.items.length > 0 ? page.items[0].sequence : 0;
  const last =
    page.items.length > 0 ? page.items[page.items.length - 1].sequence : 0;
  const sizes = PAGE_SIZES.includes(limit)
    ? PAGE_SIZES
    : [...PAGE_SIZES, limit].sort((left, right) => left - right);
  return (
    <nav className="ta-cursor" aria-label="Timeline pagination">
      <button
        type="button"
        className="ta-button"
        onClick={onPrevious}
        disabled={page.previous === null}
      >
        <ChevronLeft aria-hidden="true" size={14} />
        Previous
      </button>
      <p className="ta-cursor-status" role="status" aria-live="polite">
        {page.items.length === 0
          ? "No events on this page"
          : `#${first}–#${last} of ${page.total}`}{" "}
        · {page.items.length} shown
      </p>
      <button
        type="button"
        className="ta-button"
        onClick={onNext}
        disabled={page.next === null}
      >
        Next
        <ChevronRight aria-hidden="true" size={14} />
      </button>
      <label className="ta-field ta-inline" htmlFor="ta-page-size">
        Page size
        <select
          id="ta-page-size"
          value={limit}
          onChange={(event) => onLimit(Number(event.target.value))}
        >
          {sizes.map((size) => (
            <option key={size} value={size}>
              {size}
            </option>
          ))}
        </select>
      </label>
    </nav>
  );
}
