/**
 * Renders text with highlight ranges as safe React text nodes.
 *
 * The backend never sends HTML: it sends half-open character ranges. This
 * component turns those ranges into `<mark>` elements around plain text, so
 * hostile document content can never become markup.
 */

import { spanSegments, type HighlightSpan } from "./types";

export interface HighlightedTextProps {
  readonly text: string;
  readonly spans?: readonly HighlightSpan[];
  readonly className?: string;
}

export function HighlightedText({
  text,
  spans = [],
  className,
}: HighlightedTextProps): JSX.Element {
  const segments = spanSegments(text, spans);
  return (
    <span className={className}>
      {segments.map((segment) =>
        segment.highlighted ? (
          <mark
            key={`${segment.start}-${segment.end}`}
            className="si-highlight"
            data-term={segment.term}
          >
            {segment.text}
          </mark>
        ) : (
          <span key={`${segment.start}-${segment.end}`}>{segment.text}</span>
        ),
      )}
    </span>
  );
}
