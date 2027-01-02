import type {
  BackupInfo,
  BootData,
  ExportPayload,
  FlagHit,
  FlagInsights,
  FlagPattern,
  NodeDetail,
  NodeSummary,
  NoteLinks,
  RestoreResult,
  SearchHit,
  Settings,
  Snippet,
  TagCount,
  Template,
  TimelineEvent,
  TrashedNode,
  TreeNode,
  VaultGraph,
  VersionDetail,
  VersionSummary,
  VaultStats,
} from "./types";

type Envelope<T> = { ok: true; data: T } | { ok: false; error?: string };

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status = 0,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const DEFAULT_TIMEOUT_MS = 10_000;
const TOKEN_PLACEHOLDER = "__REDSCRIBE_TOKEN__";

/** The per-session token injected into the SPA shell by the local server. */
export function sessionToken(): string {
  const token = document.body.dataset.redscribeToken;
  return token && token !== TOKEN_PLACEHOLDER ? token : "";
}

/** Append the session token to URLs that cannot carry a custom header. */
export function withSessionToken(path: string): string {
  const token = sessionToken();
  if (!token) return path;
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}token=${encodeURIComponent(token)}`;
}

interface CallOptions {
  timeout?: number;
}

async function fetchCall<T>(
  method: string,
  body: Record<string, unknown>,
  timeout: number,
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);
  const token = sessionToken();
  let response: Response;
  try {
    response = await fetch(`/api/${method}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { "X-RedScribe-Token": token } : {}),
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError(`Request timed out after ${timeout}ms`, 0);
    }
    throw new ApiError("Cannot reach the RedScribe backend", 0);
  } finally {
    window.clearTimeout(timer);
  }
  let payload: Envelope<T> | null = null;
  try {
    payload = (await response.json()) as Envelope<T>;
  } catch {
    payload = null;
  }
  if (!response.ok || !payload || payload.ok !== true) {
    const message =
      payload && payload.ok === false && payload.error
        ? payload.error
        : `Request failed (${response.status})`;
    throw new ApiError(message, response.status);
  }
  return payload.data;
}

async function call<T>(
  method: string,
  body: Record<string, unknown> = {},
  options: CallOptions = {},
): Promise<T> {
  const timeout = options.timeout ?? DEFAULT_TIMEOUT_MS;
  // save_content is idempotent (same id + content), so one transparent retry
  // on a transient network failure is safe; HTTP errors are not retried.
  if (method === "save_content") {
    try {
      return await fetchCall<T>(method, body, timeout);
    } catch (error) {
      if (error instanceof ApiError && error.status === 0) {
        await new Promise((resolve) => window.setTimeout(resolve, 800));
        return fetchCall<T>(method, body, timeout);
      }
      throw error;
    }
  }
  return fetchCall<T>(method, body, timeout);
}

export const api = {
  boot: () => call<BootData>("boot"),
  tree: () => call<TreeNode[]>("tree"),
  node: (id: number) => call<NodeDetail>("node", { id }),
  createNote: (body: {
    template_key: string;
    title: string;
    target: string;
    parent_id: number | null;
  }) => call<NodeSummary>("create_note", body),
  createFolder: (body: { title: string; parent_id: number | null }) =>
    call<NodeSummary>("create_folder", body),
  rename: (id: number, title: string) =>
    call<NodeSummary>("rename", { id, title }),
  updateNode: (body: {
    id: number;
    title?: string;
    tags?: string;
    target?: string;
    status?: string;
    difficulty?: string;
    flag?: string;
    pinned?: boolean;
  }) => call<NodeSummary>("update_node", body),
  saveContent: (id: number, content: string) =>
    call<NodeSummary>("save_content", { id, content }),
  setPinned: (id: number, pinned: boolean) =>
    call<NodeSummary>("set_pinned", { id, pinned }),
  duplicateNode: (id: number) => call<NodeSummary>("duplicate_node", { id }),
  reorderNode: (id: number, offset: number) =>
    call<NodeSummary | null>("reorder_node", { id, offset }),
  moveNode: (
    id: number,
    parentId: number | null,
    beforeId: number | null = null,
  ) =>
    call<NodeSummary>("move_node", {
      id,
      parent_id: parentId,
      before_id: beforeId,
    }),
  trashNode: (id: number) => call<{ removed: number }>("trash_node", { id }),
  restoreNode: (id: number) => call<NodeSummary>("restore_node", { id }),
  trashedNodes: () => call<TrashedNode[]>("trashed_nodes"),
  emptyTrash: () => call<{ removed: number }>("empty_trash"),
  search: (query: string) => call<SearchHit[]>("search", { query }),
  quickJump: (query: string) => call<NodeSummary[]>("quick_jump", { query }),
  recentNotes: (limit = 10) => call<NodeSummary[]>("recent_notes", { limit }),
  stats: () => call<VaultStats>("stats"),
  collectedFlags: () => call<FlagHit[]>("collected_flags"),
  tagCounts: () => call<TagCount[]>("tag_counts"),
  notesTagged: (tag: string) => call<NodeSummary[]>("notes_tagged", { tag }),
  templates: () => call<Template[]>("templates"),
  listSnippets: () => call<Snippet[]>("list_snippets"),
  searchSnippets: (query: string) =>
    call<Snippet[]>("search_snippets", { query }),
  resolveSnippet: (command: string, target: string) =>
    call<{ command: string }>("resolve_snippet", { command, target }),
  createSnippet: (body: {
    title: string;
    command: string;
    description: string;
    tags: string;
  }) => call<Snippet>("create_snippet", body),
  updateSnippet: (body: {
    id: number;
    title: string;
    command: string;
    description: string;
    tags: string;
  }) => call<Snippet>("update_snippet", body),
  deleteSnippet: (id: number) =>
    call<{ removed: number }>("delete_snippet", { id }),
  renderPreview: (content: string) =>
    call<{ html: string }>("render_preview", { content }),
  getSettings: () => call<Settings>("get_settings"),
  setSettings: (values: Record<string, string | number>) =>
    call<Settings>("set_settings", values),
  loadDemo: () => call<{ ok: boolean }>("load_demo"),
  exportNoteMarkdown: (id: number) =>
    call<ExportPayload>("export_note_markdown", { id }),
  exportNoteHtml: (id: number) =>
    call<ExportPayload>("export_note_html", { id }),
  exportVaultHtml: () => call<ExportPayload>("export_vault_html"),
  backupVault: () => call<{ filename: string }>("backup_vault"),
  listBackups: () => call<{ backups: BackupInfo[] }>("list_backups"),
  restoreBackup: (filename: string) =>
    call<RestoreResult>("restore_backup", { filename }),
  importDocument: (
    filename: string,
    contentBase64: string,
    parentId: number | null = null,
  ) =>
    call<{
      kind: string;
      notes?: number;
      folders?: number;
      roots?: number;
      imported_files?: number;
    }>("import_document", {
      filename,
      content_base64: contentBase64,
      parent_id: parentId,
    }),
  graph: () => call<VaultGraph>("graph"),
  backlinks: (id: number) => call<NoteLinks>("backlinks", { id }),
  timeline: (folderId?: number | null, limit = 50) =>
    call<TimelineEvent[]>("timeline", {
      folder_id: folderId ?? null,
      limit,
    }),
  versions: (id: number) => call<VersionSummary[]>("list_versions", { id }),
  version: (versionId: number) =>
    call<VersionDetail>("get_version", { version_id: versionId }),
  restoreVersion: (versionId: number) =>
    call<NodeSummary>("restore_version", { version_id: versionId }),
  flagPatterns: () => call<FlagPattern[]>("flag_patterns"),
  flagInsights: () => call<FlagInsights>("flag_insights"),
  quickCapture: (body: {
    title: string;
    content: string;
    target: string;
    tags: string;
  }) => call<NodeSummary>("quick_capture", body),
};

function downloadUrl(path: string): void {
  const anchor = document.createElement("a");
  anchor.href = withSessionToken(path);
  anchor.download = "";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

export function downloadNote(id: number, format: "md" | "html"): void {
  downloadUrl(`/download/note/${id}/${format}`);
}

export function downloadVault(): void {
  downloadUrl("/download/vault/html");
}

export function downloadVaultSqlite(): void {
  downloadUrl("/download/vault/sqlite");
}
