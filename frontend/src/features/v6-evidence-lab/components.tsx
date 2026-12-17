import { useId, type KeyboardEvent, type ReactNode } from "react";

import { diffCounts, diffIsEmpty } from "./bundles";
import { asciiGutter, byteTone, formatHexCell, hexPairs } from "./hex";
import { entropyBuckets, entropyLabel, entropyPercent } from "./entropy";
import { verificationLabel } from "./format";
import {
  ACTION_LABELS,
  CUSTODY_ACTIONS,
  KIND_LABELS,
  formatOffset,
  formatSize,
  shortDigest,
  type BundleDiff,
  type CustodyAction,
  type CustodyEvent,
  type CustodyVerification,
  type EntropyReport,
  type EvidenceKind,
  type HexDump,
  type RedactionHit,
  type SignatureMatch,
  type StringHit,
} from "./types";
import { EVIDENCE_TABS, TAB_LABELS, type EvidenceTab } from "./state";

export interface ItemEntry {
  readonly name: string;
  readonly size: number;
  readonly kind: EvidenceKind;
  readonly sha256: string;
}

export function PanelHeader({
  title,
  hint,
  children,
}: {
  readonly title: string;
  readonly hint?: string;
  readonly children?: ReactNode;
}) {
  return (
    <div className="evl-panel__header">
      <div>
        <h3 className="evl-panel__title">{title}</h3>
        {hint ? <p className="evl-panel__hint">{hint}</p> : null}
      </div>
      {children ? <div className="evl-panel__actions">{children}</div> : null}
    </div>
  );
}

export function EmptyState({
  title,
  hint,
}: {
  readonly title: string;
  readonly hint?: string;
}) {
  return (
    <div className="evl-empty" role="status">
      <p className="evl-empty__title">{title}</p>
      {hint ? <p className="evl-empty__hint">{hint}</p> : null}
    </div>
  );
}

export function ItemPicker({
  items,
  selected,
  onSelect,
  label = "Evidence items",
}: {
  readonly items: readonly ItemEntry[];
  readonly selected: string;
  readonly onSelect: (name: string) => void;
  readonly label?: string;
}) {
  if (items.length === 0) {
    return (
      <EmptyState
        title="No evidence loaded"
        hint="Register a buffer to inspect."
      />
    );
  }
  const onKeyDown = (
    event: KeyboardEvent<HTMLLIElement>,
    index: number,
  ): void => {
    const key = event.key;
    let next = index;
    if (key === "ArrowDown") next = Math.min(items.length - 1, index + 1);
    else if (key === "ArrowUp") next = Math.max(0, index - 1);
    else if (key === "Home") next = 0;
    else if (key === "End") next = items.length - 1;
    else if (key === "Enter" || key === " ") {
      event.preventDefault();
      onSelect(items[index].name);
      return;
    } else {
      return;
    }
    event.preventDefault();
    onSelect(items[next].name);
  };
  return (
    <ul className="evl-items" role="listbox" aria-label={label}>
      {items.map((item, index) => {
        const active = item.name === selected;
        return (
          <li
            key={item.name}
            role="option"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            className={`evl-items__entry${active ? " is-active" : ""}`}
            onClick={() => onSelect(item.name)}
            onKeyDown={(event) => onKeyDown(event, index)}
          >
            <span className="evl-items__name">{item.name}</span>
            <span className="evl-items__meta">
              {KIND_LABELS[item.kind]} · {formatSize(item.size)}
            </span>
            <span className="evl-items__digest" title={item.sha256}>
              {shortDigest(item.sha256, 10)}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function HexViewer({
  dump,
  name,
  selectedOffset,
  onSelectOffset,
  onPage,
  onWidthChange,
}: {
  readonly dump: HexDump;
  readonly name: string;
  readonly selectedOffset: number;
  readonly onSelectOffset: (offset: number) => void;
  readonly onPage: (direction: 1 | -1) => void;
  readonly onWidthChange: (width: number) => void;
}) {
  const selectedRow = dump.rows.find(
    (row) =>
      row.offset <= selectedOffset &&
      selectedOffset < row.offset + row.bytes.length,
  );
  const selectedByte = selectedRow?.bytes[selectedOffset - selectedRow.offset];
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    const stride = dump.width;
    let next = selectedOffset;
    if (event.key === "ArrowRight") next += 1;
    else if (event.key === "ArrowLeft") next -= 1;
    else if (event.key === "ArrowDown") next += stride;
    else if (event.key === "ArrowUp") next -= stride;
    else if (event.key === "Home") next = dump.baseOffset;
    else if (event.key === "End")
      next = dump.baseOffset + Math.max(0, dump.total - 1);
    else if (event.key === "PageDown") {
      event.preventDefault();
      onPage(1);
      return;
    } else if (event.key === "PageUp") {
      event.preventDefault();
      onPage(-1);
      return;
    } else {
      return;
    }
    event.preventDefault();
    onSelectOffset(Math.max(0, Math.min(dump.total - 1, next)));
  };
  return (
    <section className="evl-panel" aria-label="Hex viewer">
      <PanelHeader
        title="Hex dump"
        hint={`${formatSize(dump.total)} in view source`}
      >
        <label className="evl-field evl-field--inline">
          <span>Row width</span>
          <select
            value={dump.width}
            onChange={(event) => onWidthChange(Number(event.target.value))}
          >
            {[8, 16, 32].map((width) => (
              <option key={width} value={width}>
                {width} bytes
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="evl-button" onClick={() => onPage(-1)}>
          Previous page
        </button>
        <button type="button" className="evl-button" onClick={() => onPage(1)}>
          Next page
        </button>
      </PanelHeader>
      {dump.rows.length === 0 ? (
        <EmptyState
          title="Nothing to render"
          hint="The selected range is empty."
        />
      ) : (
        <>
          <div
            className="evl-hex"
            role="grid"
            aria-label={`Hex dump of ${name}`}
            aria-rowcount={dump.rows.length}
            tabIndex={0}
            onKeyDown={onKeyDown}
          >
            <div className="evl-hex__row evl-hex__row--head" role="row">
              <span role="columnheader" className="evl-hex__offset">
                Offset
              </span>
              <span role="columnheader" className="evl-hex__bytes">
                Bytes
              </span>
              <span role="columnheader" className="evl-hex__ascii">
                ASCII
              </span>
            </div>
            {dump.rows.map((row) => (
              <div
                className="evl-hex__row"
                role="row"
                key={row.offset}
                aria-selected={
                  selectedOffset >= row.offset &&
                  selectedOffset < row.offset + row.bytes.length
                }
              >
                <span role="rowheader" className="evl-hex__offset">
                  {formatOffset(row.offset)}
                </span>
                <span role="gridcell" className="evl-hex__bytes">
                  {hexPairs(row).map((pair, index) => {
                    const offset = row.offset + index;
                    return (
                      <span
                        key={offset}
                        className={`evl-hex__byte is-${byteTone(row.bytes[index])}${
                          offset === selectedOffset ? " is-selected" : ""
                        }`}
                        title={`${formatOffset(offset)} ${formatHexCell(row.bytes[index])}`}
                      >
                        {pair}
                      </span>
                    );
                  })}
                </span>
                <span role="gridcell" className="evl-hex__ascii">
                  {asciiGutter(row.bytes)}
                </span>
              </div>
            ))}
          </div>
          <p className="evl-hex__status" aria-live="polite">
            {selectedByte === undefined
              ? "No byte selected"
              : `Offset ${formatOffset(selectedOffset)} · ${formatHexCell(selectedByte)} · ` +
                `decimal ${selectedByte} · ${selectedByte >= 32 && selectedByte <= 126 ? `'${String.fromCharCode(selectedByte)}'` : "non-printable"}`}
          </p>
        </>
      )}
    </section>
  );
}

export function StringsTable({
  hits,
  query,
  onQueryChange,
  selectedOffset,
  onSelect,
}: {
  readonly hits: readonly StringHit[];
  readonly query: string;
  readonly onQueryChange: (query: string) => void;
  readonly selectedOffset: number;
  readonly onSelect: (offset: number) => void;
}) {
  const onRowKeyDown = (
    event: KeyboardEvent<HTMLTableRowElement>,
    offset: number,
  ): void => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onSelect(offset);
    }
  };
  return (
    <section className="evl-panel" aria-label="Extracted strings">
      <PanelHeader title="Strings" hint={`${hits.length} printable run(s)`}>
        <label className="evl-field evl-field--inline">
          <span>Filter</span>
          <input
            type="search"
            value={query}
            placeholder="text or offset"
            onChange={(event) => onQueryChange(event.target.value)}
          />
        </label>
      </PanelHeader>
      {hits.length === 0 ? (
        <EmptyState
          title="No strings"
          hint="Lower the minimum length or clear the filter."
        />
      ) : (
        <div className="evl-table-wrap">
          <table className="evl-table">
            <caption className="evl-visually-hidden">
              Printable strings with byte offsets
            </caption>
            <thead>
              <tr>
                <th scope="col">Offset</th>
                <th scope="col">Len</th>
                <th scope="col">Enc</th>
                <th scope="col">Text</th>
              </tr>
            </thead>
            <tbody>
              {hits.map((hit) => (
                <tr
                  key={`${hit.offset}-${hit.text}`}
                  tabIndex={0}
                  aria-selected={hit.offset === selectedOffset}
                  className={hit.offset === selectedOffset ? "is-active" : ""}
                  onClick={() => onSelect(hit.offset)}
                  onKeyDown={(event) => onRowKeyDown(event, hit.offset)}
                >
                  <td className="evl-table__mono">
                    {formatOffset(hit.offset)}
                  </td>
                  <td>{hit.text.length}</td>
                  <td>{hit.encoding}</td>
                  <td className="evl-table__mono evl-table__text">
                    {hit.text}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function EntropyBar({ report }: { readonly report: EntropyReport }) {
  const buckets = entropyBuckets(report.windows);
  const percent = entropyPercent(report.overall);
  return (
    <section className="evl-panel" aria-label="Entropy">
      <PanelHeader
        title="Shannon entropy"
        hint={`${report.windows.length} window(s) of ${report.windowSize} bytes`}
      />
      <div
        className="evl-meter"
        role="meter"
        aria-label="Overall entropy"
        aria-valuemin={0}
        aria-valuemax={8}
        aria-valuenow={Math.round(report.overall * 100) / 100}
        aria-valuetext={`${report.overall.toFixed(2)} bits per byte, ${entropyLabel(report.overall)}`}
      >
        <div className="evl-meter__track">
          <div className="evl-meter__fill" style={{ width: `${percent}%` }} />
        </div>
        <div className="evl-meter__labels">
          <span>{report.overall.toFixed(2)} bits/byte</span>
          <span
            className={`evl-tone evl-tone--${report.overall < 3.5 ? "low" : report.overall < 6.5 ? "medium" : "high"}`}
          >
            {entropyLabel(report.overall)}
          </span>
        </div>
      </div>
      <div className="evl-entropy__windows" aria-hidden="true">
        {report.windows.map((window) => (
          <span
            key={window.offset}
            className={`evl-entropy__window is-${window.entropy < 3.5 ? "low" : window.entropy < 6.5 ? "medium" : "high"}`}
            style={{
              height: `${Math.max(4, entropyPercent(window.entropy))}%`,
            }}
            title={`${formatOffset(window.offset)}: ${window.entropy.toFixed(2)}`}
          />
        ))}
      </div>
      <dl className="evl-stats">
        <div>
          <dt>Windows</dt>
          <dd>{report.windows.length}</dd>
        </div>
        <div>
          <dt>Low</dt>
          <dd>{buckets.low}</dd>
        </div>
        <div>
          <dt>Medium</dt>
          <dd>{buckets.medium}</dd>
        </div>
        <div>
          <dt>High</dt>
          <dd>{buckets.high}</dd>
        </div>
      </dl>
    </section>
  );
}

export function DigestPanel({
  digest,
  size,
  signature,
}: {
  readonly digest: string;
  readonly size: number;
  readonly signature: SignatureMatch;
}) {
  return (
    <section className="evl-panel" aria-label="Evidence summary">
      <PanelHeader title="Summary" hint={signature.description} />
      <dl className="evl-facts">
        <div>
          <dt>Kind</dt>
          <dd>{KIND_LABELS[signature.kind]}</dd>
        </div>
        <div>
          <dt>Size</dt>
          <dd>{formatSize(size)}</dd>
        </div>
        <div>
          <dt>SHA-256</dt>
          <dd className="evl-mono" title={digest}>
            {shortDigest(digest, 24)}
          </dd>
        </div>
      </dl>
    </section>
  );
}

export function PreviewPane({
  text,
  hits,
}: {
  readonly text: string;
  readonly hits: readonly RedactionHit[];
}) {
  return (
    <section className="evl-panel" aria-label="Redacted preview">
      <PanelHeader title="Preview" hint={`${hits.length} redacted span(s)`} />
      <pre className="evl-preview">{text}</pre>
      {hits.length > 0 ? (
        <ul className="evl-hits" aria-label="Redaction hits">
          {hits.map((hit) => (
            <li key={`${hit.rule}-${hit.start}`}>
              <code>{hit.rule}</code> {hit.start}–{hit.end}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

export function CustodyTimeline({
  events,
  verification,
  actor,
  action,
  note,
  onActorChange,
  onActionChange,
  onNoteChange,
  onAppend,
}: {
  readonly events: readonly CustodyEvent[];
  readonly verification: CustodyVerification;
  readonly actor: string;
  readonly action: CustodyAction;
  readonly note: string;
  readonly onActorChange: (value: string) => void;
  readonly onActionChange: (value: CustodyAction) => void;
  readonly onNoteChange: (value: string) => void;
  readonly onAppend: () => void;
}) {
  const id = useId();
  return (
    <section className="evl-panel" aria-label="Chain of custody">
      <PanelHeader
        title="Chain of custody"
        hint="Append-only, hash-chained events"
      >
        <span
          className={`evl-badge evl-badge--${verification.ok ? "ok" : "danger"}`}
          role="status"
        >
          {verificationLabel(verification)}
        </span>
      </PanelHeader>
      <form
        className="evl-custody__form"
        onSubmit={(event) => {
          event.preventDefault();
          onAppend();
        }}
      >
        <label className="evl-field" htmlFor={`${id}-actor`}>
          <span>Actor</span>
          <input
            id={`${id}-actor`}
            value={actor}
            maxLength={120}
            onChange={(event) => onActorChange(event.target.value)}
          />
        </label>
        <label className="evl-field" htmlFor={`${id}-action`}>
          <span>Action</span>
          <select
            id={`${id}-action`}
            value={action}
            onChange={(event) =>
              onActionChange(event.target.value as CustodyAction)
            }
          >
            {CUSTODY_ACTIONS.map((entry) => (
              <option key={entry} value={entry}>
                {ACTION_LABELS[entry]}
              </option>
            ))}
          </select>
        </label>
        <label className="evl-field evl-field--grow" htmlFor={`${id}-note`}>
          <span>Note</span>
          <input
            id={`${id}-note`}
            value={note}
            maxLength={2000}
            onChange={(event) => onNoteChange(event.target.value)}
          />
        </label>
        <button type="submit" className="evl-button evl-button--primary">
          Record event
        </button>
      </form>
      {events.length === 0 ? (
        <EmptyState
          title="No custody events"
          hint="Record the first event to start the chain."
        />
      ) : (
        <ol className="evl-custody__events" aria-label="Custody events">
          {events.map((event) => (
            <li key={event.sequence} className="evl-custody__event">
              <span className="evl-custody__sequence">#{event.sequence}</span>
              <div className="evl-custody__body">
                <p className="evl-custody__action">
                  {ACTION_LABELS[event.action]}
                </p>
                <p className="evl-custody__note">{event.note || "No note"}</p>
                <p className="evl-custody__meta">
                  {event.actor} · digest {shortDigest(event.digest, 10)} · chain{" "}
                  {shortDigest(event.chain, 10)}
                </p>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function BundleDiffView({
  diff,
  before,
  after,
}: {
  readonly diff: BundleDiff | null;
  readonly before: string;
  readonly after: string;
}) {
  if (!diff) {
    return (
      <EmptySection
        title="No comparison yet"
        hint="Pick two registered bundles and run the diff."
      />
    );
  }
  const counts = diffCounts(diff);
  return (
    <section className="evl-panel" aria-label="Bundle diff">
      <PanelHeader title="Bundle diff" hint={`${before} → ${after}`}>
        <span className="evl-badge evl-badge--info" role="status">
          {diffIsEmpty(diff)
            ? "identical"
            : `+${counts.added} -${counts.removed} ~${counts.changed}`}
        </span>
      </PanelHeader>
      {diffIsEmpty(diff) ? (
        <EmptyState
          title="Bundles are identical"
          hint="Every item matches by name and content."
        />
      ) : (
        <div className="evl-diff">
          <DiffSection
            title="Added"
            tone="ok"
            names={diff.added.map((item) => item.name)}
          />
          <DiffSection
            title="Removed"
            tone="danger"
            names={diff.removed.map((item) => item.name)}
          />
          <DiffSection
            title="Changed"
            tone="warn"
            names={diff.changed.map(
              (change) => `${change.name} (${change.fields.join(", ")})`,
            )}
          />
        </div>
      )}
    </section>
  );
}

function DiffSection({
  title,
  tone,
  names,
}: {
  readonly title: string;
  readonly tone: "ok" | "danger" | "warn";
  readonly names: readonly string[];
}) {
  return (
    <div className={`evl-diff__section evl-diff__section--${tone}`}>
      <h4 className="evl-diff__title">
        {title} <span className="evl-diff__count">{names.length}</span>
      </h4>
      {names.length === 0 ? (
        <p className="evl-diff__none">None</p>
      ) : (
        <ul className="evl-diff__list">
          {names.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function EmptySection({
  title,
  hint,
}: {
  readonly title: string;
  readonly hint: string;
}) {
  return (
    <section className="evl-panel" aria-label={title}>
      <PanelHeader title={title} />
      <EmptyState title={title} hint={hint} />
    </section>
  );
}

export function LabTabs({
  active,
  badges,
  onChange,
}: {
  readonly active: EvidenceTab;
  readonly badges: Readonly<Record<EvidenceTab, number>>;
  readonly onChange: (tab: EvidenceTab) => void;
}) {
  const onKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ): void => {
    let next = index;
    if (event.key === "ArrowRight") next = (index + 1) % EVIDENCE_TABS.length;
    else if (event.key === "ArrowLeft") {
      next = (index - 1 + EVIDENCE_TABS.length) % EVIDENCE_TABS.length;
    } else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = EVIDENCE_TABS.length - 1;
    else return;
    event.preventDefault();
    onChange(EVIDENCE_TABS[next]);
    const target =
      event.currentTarget.parentElement?.querySelector<HTMLButtonElement>(
        `[data-tab="${EVIDENCE_TABS[next]}"]`,
      );
    target?.focus();
  };
  return (
    <div className="evl-tabs" role="tablist" aria-label="Evidence views">
      {EVIDENCE_TABS.map((tab, index) => (
        <button
          key={tab}
          type="button"
          role="tab"
          data-tab={tab}
          id={`evl-tab-${tab}`}
          aria-selected={tab === active}
          aria-controls={`evl-panel-${tab}`}
          tabIndex={tab === active ? 0 : -1}
          className={`evl-tabs__tab${tab === active ? " is-active" : ""}`}
          onClick={() => onChange(tab)}
          onKeyDown={(event) => onKeyDown(event, index)}
        >
          {TAB_LABELS[tab]}
          <span className="evl-tabs__badge">{badges[tab]}</span>
        </button>
      ))}
    </div>
  );
}

export function StatusBar({
  notice,
  custodyOk,
}: {
  readonly notice: { readonly tone: string; readonly text: string } | null;
  readonly custodyOk: boolean;
}) {
  return (
    <footer className="evl-status" role="status" aria-live="polite">
      <span
        className={`evl-status__dot evl-status__dot--${custodyOk ? "ok" : "danger"}`}
      />
      <span className="evl-status__text">
        {notice
          ? notice.text
          : "Ready. Tab between views; arrow keys move the hex cursor."}
      </span>
      {notice ? <span className="evl-status__tone">{notice.tone}</span> : null}
    </footer>
  );
}
