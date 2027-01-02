import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";
import {
  Activity,
  BookOpen,
  Database,
  Download,
  Moon,
  RotateCcw,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  Trash2,
  Upload,
} from "lucide-react";
import { api, downloadVaultSqlite } from "../../lib/api";
import { VIEW_MODES } from "../../lib/constants";
import { formatDate } from "../../lib/utils";
import type { BackupInfo, ViewMode } from "../../lib/types";
import { useMotion } from "../../motion/MotionProvider";
import { MOTION_MODE_LABEL, type MotionMode } from "../../motion/preferences";
import { useAppStore } from "../../store/useAppStore";
import { useUiStore } from "../../store/useUiStore";
import { Modal } from "./Modal";

function formatBackupSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(
    units.length - 1,
    Math.floor(Math.log(bytes) / Math.log(1024)),
  );
  const value = bytes / 1024 ** index;
  const rounded =
    index === 0 || value >= 100 ? Math.round(value) : value.toFixed(1);
  return `${rounded} ${units[index]}`;
}

function backupKindLabel(kind: string): string {
  if (kind === "migration") return "Pre-migration safety";
  if (kind === "automatic") return "Automatic";
  return "Manual";
}

export function SettingsModal() {
  const theme = useAppStore((state) => state.theme);
  const fontSize = useAppStore((state) => state.fontSize);
  const viewMode = useAppStore((state) => state.viewMode);
  const syncScroll = useAppStore((state) => state.syncScroll);
  const restoreLastNote = useAppStore((state) => state.restoreLastNote);
  const boot = useAppStore((state) => state.boot);
  const setTheme = useAppStore((state) => state.setTheme);
  const setFontSize = useAppStore((state) => state.setFontSize);
  const setViewMode = useAppStore((state) => state.setViewMode);
  const setSyncScroll = useAppStore((state) => state.setSyncScroll);
  const setRestoreLastNote = useAppStore((state) => state.setRestoreLastNote);
  const loadDemo = useAppStore((state) => state.loadDemo);
  const refreshTree = useAppStore((state) => state.refreshTree);
  const { mode, setMode } = useMotion();

  const openModal = useUiStore((state) => state.openModal);
  const askConfirm = useUiStore((state) => state.askConfirm);
  const closeModal = useUiStore((state) => state.closeModal);
  const toast = useUiStore((state) => state.toast);

  const demo = () => {
    askConfirm({
      title: "Add sample workspace",
      message:
        "This adds a small set of sample CTF notes to the current vault. Existing notes are left untouched.",
      confirmLabel: "Add samples",
      danger: false,
      action: async () => {
        try {
          await loadDemo();
          closeModal();
          toast("Sample workspace added", "success");
        } catch (error) {
          toast(
            error instanceof Error
              ? error.message
              : "Could not load the demo vault",
            "error",
          );
        }
      },
    });
  };

  const [backups, setBackups] = useState<BackupInfo[] | null>(null);
  const [backupsError, setBackupsError] = useState<string | null>(null);
  const [backupBusy, setBackupBusy] = useState(false);
  const [restoringName, setRestoringName] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const refreshBackups = useCallback(async () => {
    try {
      const result = await api.listBackups();
      setBackups(result.backups);
      setBackupsError(null);
    } catch (error) {
      setBackupsError(
        error instanceof Error ? error.message : "Could not list backups",
      );
    }
  }, []);

  useEffect(() => {
    void refreshBackups();
  }, [refreshBackups]);

  const handleBackupNow = async () => {
    setBackupBusy(true);
    try {
      const result = await api.backupVault();
      toast(`Backup saved: ${result.filename}`, "success");
      await refreshBackups();
    } catch (error) {
      toast(error instanceof Error ? error.message : "Backup failed", "error");
    } finally {
      setBackupBusy(false);
    }
  };

  const handleDownloadVault = () => {
    try {
      downloadVaultSqlite();
      toast("Preparing a copy of the vault…", "default");
    } catch {
      toast("Could not download the vault", "error");
    }
  };

  const handleImportFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setImporting(true);
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      const chunkSize = 0x8000;
      for (let offset = 0; offset < bytes.length; offset += chunkSize) {
        binary += String.fromCharCode(
          ...bytes.subarray(offset, offset + chunkSize),
        );
      }
      const contentBase64 = btoa(binary);
      const result = await api.importDocument(file.name, contentBase64);
      await refreshTree();
      const summary =
        result.kind === "markdown"
          ? `Imported ${result.imported_files ?? 0} Markdown file(s)`
          : `Imported CherryTree: ${result.notes ?? 0} notes, ${result.folders ?? 0} folders`;
      toast(summary, "success");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Import failed", "error");
    } finally {
      setImporting(false);
    }
  };

  const handleRestore = (backup: BackupInfo) => {
    askConfirm({
      title: "Restore this backup?",
      message: `“${backup.filename}” will replace the current vault contents. A safety backup of the current vault is created first, then the app reloads.`,
      confirmLabel: "Restore and reload",
      danger: true,
      action: async () => {
        setRestoringName(backup.filename);
        try {
          const result = await api.restoreBackup(backup.filename);
          toast(`Restored ${result.restored}. Reloading…`, "success");
          window.setTimeout(() => window.location.reload(), 900);
        } catch (error) {
          setRestoringName(null);
          toast(
            error instanceof Error ? error.message : "Restore failed",
            "error",
          );
        }
      },
    });
  };

  return (
    <Modal
      title="Settings"
      subtitle="Appearance, editor, and vault"
      icon={<Settings />}
      className="settings-modal"
      footer={
        <>
          <button
            type="button"
            className="btn ghost sm"
            onClick={() => openModal("help")}
          >
            <BookOpen /> Keyboard shortcuts
          </button>
          <span className="grow" />
          <button type="button" className="btn primary" onClick={closeModal}>
            Done
          </button>
        </>
      }
      label="Settings"
    >
      <div className="settings-stack">
        <section className="settings-section">
          <div className="settings-head">
            <h3>Appearance</h3>
            <p>Choose how RedScribe looks on this machine.</p>
          </div>
          <div className="theme-picker">
            <button
              type="button"
              className={`theme-card ${theme === "dark" ? "selected" : ""}`}
              onClick={() => setTheme("dark")}
            >
              <Moon />
              <span>Graphite</span>
              <small>Dark</small>
            </button>
            <button
              type="button"
              className={`theme-card light ${theme === "light" ? "selected" : ""}`}
              onClick={() => setTheme("light")}
            >
              <Sun />
              <span>Paper</span>
              <small>Light</small>
            </button>
          </div>
        </section>

        <section className="settings-section">
          <div className="settings-head">
            <h3>Motion</h3>
            <p>
              Animation intensity follows your system unless you override it.
            </p>
          </div>
          <div
            className="segmented motion-segmented"
            role="group"
            aria-label="Motion intensity"
          >
            {(["system", "full", "subtle", "off"] as MotionMode[]).map(
              (value) => (
                <button
                  key={value}
                  type="button"
                  className={mode === value ? "selected" : ""}
                  onClick={() => setMode(value)}
                >
                  {MOTION_MODE_LABEL[value]}
                </button>
              ),
            )}
          </div>
          <div className="settings-actions">
            <button
              type="button"
              className="btn ghost sm"
              onClick={() => openModal("motion")}
            >
              <Activity /> Open motion lab
            </button>
          </div>
        </section>

        <section className="settings-section">
          <div className="settings-head">
            <h3>Editor</h3>
            <p>Typography and the default workspace layout.</p>
          </div>
          <div className="settings-row">
            <label htmlFor="settings-font">Editor font size</label>
            <div className="range-row">
              <input
                id="settings-font"
                type="range"
                min={9}
                max={18}
                step={1}
                value={fontSize}
                onChange={(event) => setFontSize(Number(event.target.value))}
              />
              <span className="range-value">{fontSize}px</span>
            </div>
          </div>
          <div className="settings-row">
            <span>Default view</span>
            <div className="segmented">
              {VIEW_MODES.map((mode) => (
                <button
                  key={mode.value}
                  type="button"
                  className={viewMode === mode.value ? "selected" : ""}
                  onClick={() => setViewMode(mode.value as ViewMode)}
                >
                  {mode.label}
                </button>
              ))}
            </div>
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={syncScroll}
              onChange={(event) => setSyncScroll(event.target.checked)}
            />
            Sync editor and preview scrolling
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={restoreLastNote}
              onChange={(event) => setRestoreLastNote(event.target.checked)}
            />
            Reopen the last note when starting
          </label>
        </section>

        <section className="settings-section">
          <div className="settings-head">
            <h3>Vault</h3>
            <p>The local database that stores every note.</p>
          </div>
          <div className="vault-path">
            <ShieldCheck />
            {boot?.vault_path ?? "Loading…"}
          </div>
          <div className="vault-actions">
            <div className="settings-actions">
              <button type="button" className="btn ghost sm" onClick={demo}>
                <Sparkles /> Add sample workspace
              </button>
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => openModal("trash")}
              >
                <Trash2 /> Open trash
              </button>
            </div>
            <div className="settings-actions">
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => fileInputRef.current?.click()}
                disabled={importing}
              >
                <Upload />
                {importing ? "Importing…" : "Import file"}
              </button>
              <button
                type="button"
                className="btn ghost sm"
                onClick={handleDownloadVault}
              >
                <Download /> Download .db
              </button>
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => void handleBackupNow()}
                disabled={backupBusy}
              >
                <Database />
                {backupBusy ? "Backing up…" : "Back up now"}
              </button>
            </div>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept=".ctb,.ctd,.md,.markdown,.txt"
            onChange={(event) => void handleImportFile(event)}
            hidden
          />

          <div className="backup-panel">
            <div className="backup-panel-head">
              <h4>Backups &amp; restore</h4>
              <span>
                Snapshots are stored in a local backups/ folder next to the
                vault.
              </span>
            </div>
            {backupsError ? (
              <p className="backup-error">{backupsError}</p>
            ) : null}
            {backups === null && !backupsError ? (
              <p className="backup-hint">Loading backups…</p>
            ) : null}
            {backups && backups.length === 0 ? (
              <p className="backup-hint">
                No backups yet. Use “Back up now”; emptying the trash and schema
                upgrades also create safety copies automatically.
              </p>
            ) : null}
            {backups && backups.length > 0 ? (
              <ul className="backup-list">
                {backups.map((backup) => (
                  <li key={backup.filename} className="backup-item">
                    <div className="backup-meta">
                      <span className="backup-name" title={backup.filename}>
                        {backup.filename}
                      </span>
                      <span className="backup-sub">
                        {backupKindLabel(backup.kind)} ·{" "}
                        {formatBackupSize(backup.size_bytes)} ·{" "}
                        {formatDate(backup.modified_at, true)}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn ghost sm backup-restore"
                      disabled={restoringName !== null}
                      onClick={() => handleRestore(backup)}
                    >
                      <RotateCcw />
                      {restoringName === backup.filename
                        ? "Restoring…"
                        : "Restore"}
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </section>
      </div>
    </Modal>
  );
}
