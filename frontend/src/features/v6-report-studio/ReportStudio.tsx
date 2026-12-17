/**
 * Report studio surface wiring the store, the deterministic pagination engine
 * and the presentational panels together.
 *
 * The component works fully offline: pagination and exports are computed in
 * the browser with the same rules as the Python backend. When a
 * {@link ReportClient} is supplied, a backend check button becomes available.
 */

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";

import type { ReportClient } from "./api";
import { ExportBar } from "./ExportBar";
import { OutlineTree } from "./OutlineTree";
import { PageCanvas } from "./PageCanvas";
import { PageDesigner } from "./PageDesigner";
import { buildOutline } from "./outline";
import { paginateDocument } from "./paginate";
import { renderExport } from "./render";
import { useReportStudioStore } from "./state";
import { ThemePicker } from "./ThemePicker";
import { PRINT_THEMES, defaultTheme, themeCssVariables } from "./theme";
import { EXPORT_LABELS, type ReportDocument, type Theme } from "./types";

export interface ReportStudioProps {
  readonly document?: ReportDocument;
  readonly themes?: readonly Theme[];
  readonly client?: ReportClient;
}

export function ReportStudio({
  document,
  themes = PRINT_THEMES,
  client,
}: ReportStudioProps): JSX.Element {
  const state = useReportStudioStore();
  const dispatch = state.dispatch;
  const applied = useRef<string>("");
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    if (!document) return;
    const key = `${document.id}:${document.revision}`;
    if (applied.current === key) return;
    applied.current = key;
    dispatch({ type: "document/set", document });
  }, [document, dispatch]);

  const theme = useMemo(
    () => themes.find((entry) => entry.id === state.themeId) ?? defaultTheme(),
    [themes, state.themeId],
  );
  const pagination = useMemo(
    () => paginateDocument(state.document, theme),
    [state.document, theme],
  );
  const outline = useMemo(() => buildOutline(state.document), [state.document]);

  const style = themeCssVariables(theme) as unknown as CSSProperties;

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    const modifier = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (modifier && key === "z" && !event.shiftKey) {
      event.preventDefault();
      dispatch({ type: "history/undo" });
    } else if (modifier && (key === "y" || (key === "z" && event.shiftKey))) {
      event.preventDefault();
      dispatch({ type: "history/redo" });
    }
  };

  const handleExport = (): void => {
    const body = renderExport(
      state.document,
      theme,
      state.exportFormat,
      pagination,
    );
    dispatch({ type: "export/body", body });
    dispatch({
      type: "status/set",
      status: `Rendered ${EXPORT_LABELS[state.exportFormat]} · ${pagination.pages.length} pages`,
    });
  };

  const checkBackend = async (): Promise<void> => {
    if (!client) return;
    setSyncing(true);
    try {
      const reply = await client.health();
      const status =
        typeof reply.data.status === "string" ? reply.data.status : "ok";
      dispatch({
        type: "status/set",
        status: `Backend ${status} · ${reply.meta.requestId}`,
      });
    } catch (error) {
      dispatch({
        type: "status/set",
        status:
          error instanceof Error
            ? `Backend error: ${error.message}`
            : "Backend error",
      });
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="rs-studio" style={style} onKeyDown={handleKeyDown}>
      <header className="rs-toolbar">
        <div className="rs-toolbar-title">
          <h1>Report studio</h1>
          <div className="rs-title-field">
            <label htmlFor="rs-document-title">Report title</label>
            <input
              id="rs-document-title"
              type="text"
              value={state.document.title}
              onChange={(event) =>
                dispatch({
                  type: "document/patch",
                  patch: { title: event.target.value },
                })
              }
            />
          </div>
        </div>
        <div className="rs-toolbar-actions">
          <span className="rs-status" role="status" aria-live="polite">
            {state.status || `${pagination.pages.length} pages · ${theme.name}`}
          </span>
          <button
            type="button"
            className="rs-button"
            onClick={() => dispatch({ type: "history/undo" })}
            disabled={state.past.length === 0}
            aria-keyshortcuts="Control+Z"
          >
            Undo
          </button>
          <button
            type="button"
            className="rs-button"
            onClick={() => dispatch({ type: "history/redo" })}
            disabled={state.future.length === 0}
            aria-keyshortcuts="Control+Shift+Z"
          >
            Redo
          </button>
          {client ? (
            <button
              type="button"
              className="rs-button"
              onClick={() => {
                void checkBackend();
              }}
              disabled={syncing}
            >
              {syncing ? "Checking…" : "Check backend"}
            </button>
          ) : null}
        </div>
      </header>

      <div className="rs-workspace">
        <aside className="rs-panel rs-panel--outline">
          <OutlineTree
            document={state.document}
            selectedId={state.selectedSectionId}
            expanded={state.expanded}
            onSelect={(sectionId) => {
              dispatch({ type: "section/select", sectionId });
              dispatch({
                type: "page/set",
                page: pagination.sectionPages[sectionId] ?? 1,
              });
            }}
            onToggle={(sectionId) =>
              dispatch({ type: "section/toggle", sectionId })
            }
            onExpandAll={() => dispatch({ type: "section/expandAll" })}
            onMove={(sectionId, delta) =>
              dispatch({ type: "section/move", sectionId, delta })
            }
          />
          <p className="rs-outline-stats rs-muted">
            {outline.length} top-level sections · {pagination.toc.length} TOC
            rows · {pagination.overflow.length} overflow
          </p>
        </aside>

        <PageCanvas
          document={state.document}
          theme={theme}
          pagination={pagination}
          zoom={state.zoom}
          activePage={state.activePage}
          onPageChange={(page) => dispatch({ type: "page/set", page })}
          onZoom={(zoom) => dispatch({ type: "zoom/set", zoom })}
        />

        <aside className="rs-panel rs-panel--inspector">
          <ThemePicker
            themes={themes}
            selectedId={state.themeId}
            onChange={(themeId) => dispatch({ type: "theme/set", themeId })}
          />
          <PageDesigner
            layout={state.layout}
            widowLines={state.document.widowLines}
            orphanLines={state.document.orphanLines}
            onApply={(layout) => {
              dispatch({ type: "layout/patch", patch: layout });
              dispatch({ type: "status/set", status: "Page design applied" });
            }}
            onPolicy={(widowLines, orphanLines) =>
              dispatch({
                type: "document/patch",
                patch: { widowLines, orphanLines },
              })
            }
          />
        </aside>
      </div>

      <ExportBar
        format={state.exportFormat}
        body={state.exportBody}
        onFormat={(format) => dispatch({ type: "export/format", format })}
        onExport={handleExport}
      />
    </div>
  );
}
