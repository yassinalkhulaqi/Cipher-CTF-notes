/**
 * Paginated print preview with zoom and keyboard page navigation.
 *
 * Pages come from the deterministic pagination engine; the canvas only
 * projects them. The preview sheet is sized from the layout in points (1pt =
 * 1px on screen) and scaled with a CSS transform so zoom never reflows text.
 */

import { useId, type KeyboardEvent } from "react";

import {
  findSection,
  formatPageNumber,
  pageByNumber,
  pageHeight,
  pageWidth,
  type Pagination,
  type PageKind,
  type ReportBlock,
  type ReportDocument,
  type ReportPage,
  type Theme,
} from "./types";
import { MAX_ZOOM, MIN_ZOOM, ZOOM_STEP } from "./types";

export interface PageCanvasProps {
  readonly document: ReportDocument;
  readonly theme: Theme;
  readonly pagination: Pagination;
  readonly zoom: number;
  readonly activePage: number;
  readonly onPageChange: (page: number) => void;
  readonly onZoom: (zoom: number) => void;
}

const PAGE_KIND_LABELS: Record<PageKind, string> = {
  cover: "Cover",
  toc: "Contents",
  content: "Content",
  appendix: "Appendix",
};

function PreviewBlock({
  block,
}: {
  readonly block: ReportBlock;
}): JSX.Element | null {
  switch (block.kind) {
    case "heading":
      return (
        <h3 className={`rs-preview-heading rs-preview-heading--${block.level}`}>
          {block.text}
        </h3>
      );
    case "paragraph":
      return (
        <p className={`rs-preview-paragraph rs-align-${block.align}`}>
          {block.text}
        </p>
      );
    case "code":
      return (
        <figure className="rs-preview-code">
          {block.caption ? <figcaption>{block.caption}</figcaption> : null}
          <pre>
            <code>{block.code}</code>
          </pre>
        </figure>
      );
    case "table":
      return (
        <table className="rs-preview-table">
          {block.caption ? <caption>{block.caption}</caption> : null}
          <thead>
            <tr>
              {block.columns.map((column) => (
                <th key={column} scope="col">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      );
    case "image":
      return (
        <figure className="rs-preview-image" role="img" aria-label={block.alt}>
          <div className="rs-preview-image-box" aria-hidden="true">
            <span>{block.alt}</span>
            <span className="rs-preview-image-meta">
              {block.mime}
              {block.widthPx > 0 && block.heightPx > 0
                ? ` · ${block.widthPx}×${block.heightPx}`
                : ""}
            </span>
          </div>
          {block.caption ? <figcaption>{block.caption}</figcaption> : null}
        </figure>
      );
    case "findings":
      return (
        <section className="rs-preview-findings" aria-label={block.title}>
          <h4>{block.title}</h4>
          <ul>
            {block.findings.map((finding) => (
              <li key={finding.findingId}>
                <span
                  className={`rs-severity rs-severity--${finding.severity}`}
                >
                  {finding.severity.toUpperCase()}
                </span>{" "}
                <strong>{finding.title}</strong>{" "}
                <span className="rs-muted">CVSS {finding.cvss.toFixed(1)}</span>
                {finding.summary ? <p>{finding.summary}</p> : null}
              </li>
            ))}
          </ul>
        </section>
      );
    case "quote":
      return (
        <blockquote className="rs-preview-quote">
          <p>{block.text}</p>
          {block.attribution ? <footer>{block.attribution}</footer> : null}
        </blockquote>
      );
    case "list": {
      const Tag = block.ordered ? "ol" : "ul";
      return (
        <Tag className="rs-preview-list">
          {block.items.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </Tag>
      );
    }
    case "divider":
      return <hr className="rs-preview-divider" />;
    case "page_break":
      return null;
  }
}

function PageSheet({
  document,
  pagination,
  page,
}: {
  readonly document: ReportDocument;
  readonly pagination: Pagination;
  readonly page: ReportPage;
}): JSX.Element {
  const layout = document.layout;
  const sheetStyle = {
    width: `${pageWidth(layout)}px`,
    minHeight: `${pageHeight(layout)}px`,
    paddingTop: `${layout.margins.top}px`,
    paddingRight: `${layout.margins.right}px`,
    paddingBottom: `${layout.margins.bottom}px`,
    paddingLeft: `${layout.margins.left}px`,
  } as const;

  const header = layout.showHeader ? (
    <header className="rs-sheet-header" aria-hidden="true">
      <span>{layout.headerText || document.title}</span>
      <span>{document.organization}</span>
    </header>
  ) : null;
  const number =
    layout.pageNumbers && page.numbered ? formatPageNumber(page.number) : "";
  const footer = layout.showFooter ? (
    <footer className="rs-sheet-footer" aria-hidden="true">
      <span>{layout.footerText || document.classification}</span>
      <span>{number}</span>
    </footer>
  ) : null;

  let body: JSX.Element;
  if (page.kind === "cover") {
    body = (
      <div className="rs-sheet-cover">
        <h2>{document.title}</h2>
        {document.subtitle ? (
          <p className="rs-sheet-subtitle">{document.subtitle}</p>
        ) : null}
        {document.classification ? (
          <p className="rs-sheet-classification">{document.classification}</p>
        ) : null}
        <dl>
          {document.author ? (
            <>
              <dt>Author</dt>
              <dd>{document.author}</dd>
            </>
          ) : null}
          {document.organization ? (
            <>
              <dt>Organization</dt>
              <dd>{document.organization}</dd>
            </>
          ) : null}
          {document.dateLabel ? (
            <>
              <dt>Date</dt>
              <dd>{document.dateLabel}</dd>
            </>
          ) : null}
        </dl>
      </div>
    );
  } else if (page.kind === "toc") {
    body = (
      <nav className="rs-sheet-toc" aria-label="Table of contents preview">
        <h2>Contents</h2>
        <ol>
          {pagination.toc.map((entry) => (
            <li key={entry.sectionId} className={`rs-toc-level-${entry.level}`}>
              <span>{entry.title}</span>
              <span className="rs-toc-dots" aria-hidden="true" />
              <span>{entry.page}</span>
            </li>
          ))}
        </ol>
      </nav>
    );
  } else {
    body = (
      <div className="rs-sheet-body">
        {page.blocks.map((placed, index) => {
          if (placed.part > 1) {
            return (
              <p
                key={`${placed.blockId}-${index}`}
                className="rs-preview-continuation"
              >
                (continued)
              </p>
            );
          }
          const section = findSection(document, placed.sectionId);
          if (
            placed.blockId === `section-title-${placed.sectionId}` &&
            section
          ) {
            const Tag =
              section.level === 1 ? "h2" : section.level === 2 ? "h3" : "h4";
            return (
              <Tag
                key={`${placed.blockId}-${index}`}
                className="rs-preview-section-title"
              >
                {section.title}
              </Tag>
            );
          }
          const block = section?.blocks.find(
            (entry) => entry.blockId === placed.blockId,
          );
          if (!block) {
            return (
              <p key={`${placed.blockId}-${index}`} className="rs-muted">
                {placed.blockId}
              </p>
            );
          }
          return (
            <div
              key={`${placed.blockId}-${index}`}
              className="rs-preview-block"
              data-block={block.blockId}
            >
              <PreviewBlock block={block} />
            </div>
          );
        })}
      </div>
    );
  }

  return (
    <article
      className={`rs-sheet rs-sheet--${page.kind}`}
      style={sheetStyle}
      aria-label={`Page ${page.number}: ${PAGE_KIND_LABELS[page.kind]}`}
    >
      {header}
      {body}
      {footer}
    </article>
  );
}

export function PageCanvas({
  document,
  theme,
  pagination,
  zoom,
  activePage,
  onPageChange,
  onZoom,
}: PageCanvasProps): JSX.Element {
  const total = pagination.pages.length;
  const current = Math.min(Math.max(1, activePage), Math.max(1, total));
  const page = pageByNumber(pagination, current);
  const zoomLabelId = useId();

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    if (event.key === "ArrowRight" || event.key === "PageDown") {
      event.preventDefault();
      onPageChange(Math.min(total, current + 1));
    } else if (event.key === "ArrowLeft" || event.key === "PageUp") {
      event.preventDefault();
      onPageChange(Math.max(1, current - 1));
    } else if (event.key === "Home") {
      event.preventDefault();
      onPageChange(1);
    } else if (event.key === "End") {
      event.preventDefault();
      onPageChange(total);
    } else if (event.key === "+" || event.key === "=") {
      event.preventDefault();
      onZoom(Math.min(MAX_ZOOM, zoom + ZOOM_STEP));
    } else if (event.key === "-") {
      event.preventDefault();
      onZoom(Math.max(MIN_ZOOM, zoom - ZOOM_STEP));
    } else if (event.key === "0") {
      event.preventDefault();
      onZoom(1);
    }
  };

  return (
    <section className="rs-canvas" aria-label="Print preview">
      <div className="rs-canvas-toolbar">
        <div className="rs-zoom-controls" role="group" aria-label="Zoom">
          <button
            type="button"
            className="rs-button"
            onClick={() => onZoom(Math.max(MIN_ZOOM, zoom - ZOOM_STEP))}
            disabled={zoom <= MIN_ZOOM}
            aria-label="Zoom out"
          >
            −
          </button>
          <output id={zoomLabelId} className="rs-zoom-value" aria-live="polite">
            {Math.round(zoom * 100)}%
          </output>
          <button
            type="button"
            className="rs-button"
            onClick={() => onZoom(Math.min(MAX_ZOOM, zoom + ZOOM_STEP))}
            disabled={zoom >= MAX_ZOOM}
            aria-label="Zoom in"
          >
            +
          </button>
          <button type="button" className="rs-button" onClick={() => onZoom(1)}>
            Fit
          </button>
          <label className="rs-zoom-slider">
            <span className="rs-visually-hidden">Zoom level</span>
            <input
              type="range"
              min={MIN_ZOOM}
              max={MAX_ZOOM}
              step={ZOOM_STEP}
              value={zoom}
              aria-labelledby={zoomLabelId}
              onChange={(event) => onZoom(Number(event.target.value))}
            />
          </label>
        </div>
        <div className="rs-page-nav" role="group" aria-label="Page navigation">
          <button
            type="button"
            className="rs-button"
            onClick={() => onPageChange(Math.max(1, current - 1))}
            disabled={current <= 1}
          >
            Previous
          </button>
          <span className="rs-page-counter" aria-live="polite">
            Page {formatPageNumber(current)} of{" "}
            {formatPageNumber(Math.max(1, total))}
            {page ? ` · ${PAGE_KIND_LABELS[page.kind]}` : ""}
          </span>
          <button
            type="button"
            className="rs-button"
            onClick={() => onPageChange(Math.min(total, current + 1))}
            disabled={current >= total}
          >
            Next
          </button>
        </div>
      </div>

      <div className="rs-canvas-body">
        <ol className="rs-page-rail" aria-label="Pages">
          {pagination.pages.map((entry) => (
            <li key={entry.number}>
              <button
                type="button"
                className={`rs-page-chip${entry.number === current ? " is-active" : ""}`}
                aria-current={entry.number === current ? "page" : undefined}
                onClick={() => onPageChange(entry.number)}
              >
                <span className="rs-page-chip-number">{entry.number}</span>
                <span className="rs-page-chip-kind">
                  {PAGE_KIND_LABELS[entry.kind]}
                </span>
              </button>
            </li>
          ))}
        </ol>

        <div
          className="rs-preview-scroll"
          role="region"
          aria-label="Page preview"
          tabIndex={0}
          onKeyDown={handleKeyDown}
        >
          {page ? (
            <div
              className="rs-zoom-stage"
              style={{
                transform: `scale(${zoom})`,
                transformOrigin: "top center",
              }}
            >
              <PageSheet
                document={document}
                pagination={pagination}
                page={page}
              />
            </div>
          ) : (
            <p className="rs-muted">No pages to preview.</p>
          )}
        </div>
      </div>

      <p className="rs-canvas-hint rs-muted">
        {theme.name}: arrow keys change pages, +/− zoom, 0 resets.
      </p>
    </section>
  );
}
