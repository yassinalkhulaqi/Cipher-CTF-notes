import { useReducer, useRef, useState, type KeyboardEvent } from "react";

import {
  BundleDiffView,
  CustodyTimeline,
  DigestPanel,
  EntropyBar,
  HexViewer,
  ItemPicker,
  LabTabs,
  PanelHeader,
  PreviewPane,
  StatusBar,
  StringsTable,
  type ItemEntry,
} from "./components";
import { makeBundle, makeBundleItem } from "./bundles";
import { verifyCustody } from "./custody";
import { sha256Hex } from "./digest";
import { matchSignature } from "./magic";
import {
  cycleTab,
  currentDigest,
  currentDump,
  currentEntropy,
  currentPreview,
  currentSignature,
  currentStrings,
  initialLabState,
  reduceLab,
  selectedBytes,
  selectedItem,
  tabBadge,
  type EvidenceTab,
  type LabItem,
  type LabState,
} from "./state";
import { formatCount } from "./format";
import { utf8Bytes, type CustodyAction } from "./types";

import "./evidence-lab.css";

export interface EvidenceLabSurfaceProps {
  readonly items?: readonly LabItem[];
  readonly title?: string;
  readonly subtitle?: string;
}

export interface SurfaceShortcut {
  readonly key: string;
  readonly label: string;
  readonly description: string;
}

export const SURFACE_SHORTCUTS: readonly SurfaceShortcut[] = [
  { key: "[", label: "[", description: "Previous evidence view" },
  { key: "]", label: "]", description: "Next evidence view" },
  { key: "escape", label: "Esc", description: "Clear the string filter" },
  { key: "arrows", label: "↑ ↓ ← →", description: "Move the hex cursor" },
  {
    key: "pagedown",
    label: "PgDn / PgUp",
    description: "Page through the hex dump",
  },
];

export function surfaceTitle(title?: string): string {
  return title?.trim() || "Evidence lab";
}

export function surfaceSubtitle(subtitle?: string): string {
  return (
    subtitle?.trim() || "Binary inspection, redaction and chain of custody"
  );
}

export function surfaceAriaLabel(title?: string): string {
  return `${surfaceTitle(title)} workspace`;
}

export function surfaceCounts(state: LabState): string {
  return [
    `${formatCount(state.items.length)} item(s)`,
    `${formatCount(state.custody.length)} custody event(s)`,
    `${formatCount(state.bundles.length)} bundle(s)`,
  ].join(" · ");
}

export function itemEntries(state: LabState): readonly ItemEntry[] {
  return state.items.map((item) => ({
    name: item.name,
    size: item.bytes.length,
    kind: matchSignature(item.bytes, item.name).kind,
    sha256: sha256Hex(item.bytes),
  }));
}

export const SEED_ITEMS: readonly LabItem[] = [
  {
    name: "welcome.txt",
    bytes: utf8Bytes(
      "RedScribe evidence lab\n" +
        "api_key = sk-demo-0123456789abcdef\n" +
        "authorization: Bearer demo-token-abcdefghijkl\n" +
        "Everything here is deterministic.\n",
    ),
  },
  {
    name: "sample.png",
    bytes: Uint8Array.from([
      0x89,
      0x50,
      0x4e,
      0x47,
      0x0d,
      0x0a,
      0x1a,
      0x0a,
      0x00,
      0x00,
      0x00,
      0x0d,
      ...utf8Bytes("IHDR-evidence"),
      0x00,
      0x01,
      0x02,
      0x03,
      0x04,
      0x05,
      0x06,
      0x07,
    ]),
  },
  {
    name: "payload.bin",
    bytes: Uint8Array.from(
      Array.from({ length: 256 }, (_, index) => (index * 37) % 256),
    ),
  },
  {
    name: "notes.md",
    bytes: utf8Bytes(
      "# Case notes\n\n- Collected from an authorized engagement\n- Verified with SHA-256\n",
    ),
  },
];

export function EvidenceLabSurface({
  items = SEED_ITEMS,
  title,
  subtitle,
}: EvidenceLabSurfaceProps) {
  const [state, dispatch] = useReducer(reduceLab, items, initialLabState);
  const [actor, setActor] = useState("analyst");
  const [action, setAction] = useState<CustodyAction>("inspected");
  const [note, setNote] = useState("");
  const [bundleName, setBundleName] = useState("");
  const [beforeBundle, setBeforeBundle] = useState("");
  const [afterBundle, setAfterBundle] = useState("");
  const rootRef = useRef<HTMLElement>(null);

  const selected = selectedItem(state);
  const dump = currentDump(state);
  const entropy = currentEntropy(state);
  const strings = currentStrings(state);
  const signature = currentSignature(state);
  const digest = currentDigest(state);
  const preview = currentPreview(state);
  const verification = verifyCustody(state.custody);
  const badges: Record<EvidenceTab, number> = {
    hex: tabBadge(state, "hex"),
    strings: tabBadge(state, "strings"),
    entropy: tabBadge(state, "entropy"),
    custody: tabBadge(state, "custody"),
    bundles: tabBadge(state, "bundles"),
  };

  const onKeyDown = (event: KeyboardEvent<HTMLElement>): void => {
    if (event.key === "]") {
      event.preventDefault();
      dispatch({ type: "tab", tab: cycleTab(state.tab, 1) });
    } else if (event.key === "[") {
      event.preventDefault();
      dispatch({ type: "tab", tab: cycleTab(state.tab, -1) });
    } else if (event.key === "Escape" && state.query) {
      event.preventDefault();
      dispatch({ type: "query", query: "" });
    }
  };

  const recordCustody = (): void => {
    dispatch({
      type: "appendCustody",
      input: { actor, action, digest, note },
    });
    setNote("");
  };

  const registerBundle = (): void => {
    try {
      const name = bundleName.trim() || `case-${state.bundles.length + 1}`;
      const bundle = makeBundle(
        name,
        state.items.map((item) =>
          makeBundleItem({
            name: item.name,
            digest: sha256Hex(item.bytes),
            size: item.bytes.length,
            kind: matchSignature(item.bytes, item.name).kind,
          }),
        ),
      );
      dispatch({ type: "registerBundle", bundle });
      setBundleName("");
    } catch (error) {
      dispatch({
        type: "notice",
        tone: "error",
        text: error instanceof Error ? error.message : String(error),
      });
    }
  };

  return (
    <section
      ref={rootRef}
      className="evl-surface"
      aria-label={surfaceAriaLabel(title)}
      onKeyDown={onKeyDown}
    >
      <header className="evl-surface__header">
        <div>
          <h2 className="evl-surface__title">{surfaceTitle(title)}</h2>
          <p className="evl-surface__subtitle">{surfaceSubtitle(subtitle)}</p>
        </div>
        <p className="evl-surface__counts">{surfaceCounts(state)}</p>
      </header>

      <div className="evl-surface__body">
        <aside className="evl-surface__rail" aria-label="Evidence library">
          <section className="evl-panel" aria-label="Evidence items">
            <PanelHeader
              title="Evidence"
              hint={`${state.items.length} loaded`}
            />
            <ItemPicker
              items={itemEntries(state)}
              selected={state.selected}
              onSelect={(name) => dispatch({ type: "select", name })}
            />
          </section>
          <DigestPanel
            digest={digest}
            size={selectedBytes(state).length}
            signature={signature}
          />
          <section className="evl-panel" aria-label="Shortcuts">
            <PanelHeader title="Shortcuts" />
            <ul className="evl-shortcuts">
              {SURFACE_SHORTCUTS.map((shortcut) => (
                <li key={shortcut.key}>
                  <kbd>{shortcut.label}</kbd> {shortcut.description}
                </li>
              ))}
            </ul>
          </section>
        </aside>

        <main className="evl-surface__main">
          <LabTabs
            active={state.tab}
            badges={badges}
            onChange={(tab) => dispatch({ type: "tab", tab })}
          />
          <div
            className="evl-surface__panel"
            role="tabpanel"
            id={`evl-panel-${state.tab}`}
            aria-labelledby={`evl-tab-${state.tab}`}
            tabIndex={0}
          >
            {!selected ? (
              <p className="evl-empty__title">
                Select an evidence item to begin.
              </p>
            ) : state.tab === "hex" ? (
              <HexViewer
                dump={dump}
                name={state.selected}
                selectedOffset={state.offset}
                onSelectOffset={(offset) =>
                  dispatch({ type: "offset", offset })
                }
                onPage={(direction) => dispatch({ type: "page", direction })}
                onWidthChange={(width) => dispatch({ type: "width", width })}
              />
            ) : state.tab === "strings" ? (
              <StringsTable
                hits={strings}
                query={state.query}
                onQueryChange={(query) => dispatch({ type: "query", query })}
                selectedOffset={state.offset}
                onSelect={(offset) => dispatch({ type: "offset", offset })}
              />
            ) : state.tab === "entropy" ? (
              <>
                <EntropyBar report={entropy} />
                <PreviewPane text={preview.text} hits={preview.hits} />
              </>
            ) : state.tab === "custody" ? (
              <CustodyTimeline
                events={state.custody}
                verification={verification}
                actor={actor}
                action={action}
                note={note}
                onActorChange={setActor}
                onActionChange={setAction}
                onNoteChange={setNote}
                onAppend={recordCustody}
              />
            ) : (
              <>
                <section className="evl-panel" aria-label="Bundles">
                  <PanelHeader
                    title="Bundles"
                    hint="Deterministic manifests over the loaded items"
                  />
                  <div className="evl-bundle__form">
                    <label className="evl-field">
                      <span>New bundle name</span>
                      <input
                        value={bundleName}
                        placeholder={`case-${state.bundles.length + 1}`}
                        onChange={(event) => setBundleName(event.target.value)}
                      />
                    </label>
                    <button
                      type="button"
                      className="evl-button evl-button--primary"
                      onClick={registerBundle}
                    >
                      Register bundle
                    </button>
                  </div>
                  <div className="evl-bundle__form">
                    <label className="evl-field">
                      <span>Before</span>
                      <select
                        value={beforeBundle}
                        onChange={(event) =>
                          setBeforeBundle(event.target.value)
                        }
                      >
                        <option value="">Select bundle</option>
                        {state.bundles.map((bundle) => (
                          <option key={bundle.name} value={bundle.name}>
                            {bundle.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="evl-field">
                      <span>After</span>
                      <select
                        value={afterBundle}
                        onChange={(event) => setAfterBundle(event.target.value)}
                      >
                        <option value="">Select bundle</option>
                        {state.bundles.map((bundle) => (
                          <option key={bundle.name} value={bundle.name}>
                            {bundle.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      className="evl-button"
                      onClick={() =>
                        dispatch({
                          type: "diff",
                          before: beforeBundle,
                          after: afterBundle,
                        })
                      }
                    >
                      Compare
                    </button>
                  </div>
                  {state.bundles.length === 0 ? (
                    <p className="evl-panel__hint">
                      No bundles registered yet.
                    </p>
                  ) : (
                    <ul className="evl-bundle__list">
                      {state.bundles.map((bundle) => (
                        <li key={bundle.name}>
                          <span className="evl-mono">{bundle.name}</span>
                          <span>
                            {bundle.items.length} item(s) ·{" "}
                            {bundle.items.reduce(
                              (sum, item) => sum + item.size,
                              0,
                            )}{" "}
                            bytes
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
                <BundleDiffView
                  diff={state.diff}
                  before={beforeBundle}
                  after={afterBundle}
                />
              </>
            )}
          </div>
        </main>
      </div>

      <StatusBar notice={state.notice} custodyOk={verification.ok} />
    </section>
  );
}
