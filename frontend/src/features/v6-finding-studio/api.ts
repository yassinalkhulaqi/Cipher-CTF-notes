import {
  DEFAULT_QUERY,
  SEVERITY_WEIGHT,
  Severity,
  isApiFailure,
  type ApiEnvelope,
  type ApiFailure,
  type ApiMeta,
  type CreateFindingInput,
  type CvssPreviewResponse,
  type DedupeCandidate,
  type DedupeMergeInput,
  type DedupeMergeResult,
  type ExportOptions,
  type ExportResult,
  type Finding,
  type FindingListResponse,
  type FindingQuery,
  type StudioStats,
  type TransitionInput,
  type UpdateFindingInput,
} from "./types";
import {
  computeFacets,
  computeStats,
  createFinding,
  dedupeKeyForFinding,
  evaluateTransition,
  filterFindings,
  mergeDuplicates,
  normalizeQuery,
  nowIso,
  paginate,
  sortFindings,
  suggestDedupe,
  toDigest,
} from "./state";
import { explainScore, parseVector, scoreFromInput } from "./cvss";
import { csvEscape } from "./format";

export interface FindingClientOptions {
  request?: (request: Request) => Promise<Response>;
  version?: string;
  seed?: Finding[];
}

export class FindingClientError extends Error {
  readonly code: string;
  readonly details: string[];

  constructor(code: string, message: string, details: string[] = []) {
    super(message);
    this.name = "FindingClientError";
    this.code = code;
    this.details = details;
  }
}

interface LocalResult {
  status: number;
  body: unknown;
}

function cloneFinding(finding: Finding): Finding {
  return {
    ...finding,
    cvss: {
      ...finding.cvss,
      metrics: { ...finding.cvss.metrics },
      errors: [...finding.cvss.errors],
    },
    cwe: [...finding.cwe],
    cve: [...finding.cve],
    tags: [...finding.tags],
    assets: [...finding.assets],
    evidence: finding.evidence.map((item) => ({ ...item })),
    reproduction: finding.reproduction.map((item) => ({ ...item })),
    remediation: finding.remediation.map((item) => ({
      ...item,
      references: [...item.references],
    })),
    references: finding.references.map((item) => ({ ...item })),
  };
}

function parseQueryString(search: string): Partial<FindingQuery> {
  const params = new URLSearchParams(search);
  const list = (key: string): string[] => {
    const value = params.get(key);
    if (!value) return [];
    return value
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
  };
  const query: Partial<FindingQuery> = {};
  if (params.has("text")) query.text = params.get("text") ?? "";
  if (params.has("states"))
    query.states = list("states") as FindingQuery["states"];
  if (params.has("severities")) {
    query.severities = list("severities") as FindingQuery["severities"];
  }
  if (params.has("confidences")) {
    query.confidences = list("confidences") as FindingQuery["confidences"];
  }
  if (params.has("tags")) query.tags = list("tags");
  if (params.has("assignee")) query.assignee = params.get("assignee") ?? "";
  if (params.has("dedupeKey")) query.dedupeKey = params.get("dedupeKey") ?? "";
  if (params.has("sort"))
    query.sort = (params.get("sort") ?? "updated") as FindingQuery["sort"];
  if (params.has("direction")) {
    query.direction = params.get("direction") === "asc" ? "asc" : "desc";
  }
  if (params.has("page")) query.page = Number(params.get("page") ?? "1");
  if (params.has("perPage")) {
    query.perPage = Number(params.get("perPage") ?? "25");
  }
  if (params.has("includeArchived")) {
    query.includeArchived = params.get("includeArchived") === "true";
  }
  return query;
}

export function findingsToJson(findings: Finding[]): string {
  return JSON.stringify(
    findings.map((finding) => ({
      ...finding,
      dedupeKey: dedupeKeyForFinding(finding),
    })),
    null,
    2,
  );
}

export function findingsToMarkdown(findings: Finding[]): string {
  const lines: string[] = ["# Finding export", ""];
  for (const finding of findings) {
    lines.push(`## ${finding.key} ${finding.title}`);
    lines.push("");
    lines.push(`- Severity: ${finding.severity}`);
    lines.push(`- State: ${finding.state}`);
    lines.push(`- Confidence: ${finding.confidence}`);
    lines.push(
      `- CVSS: ${finding.cvss.vector} (${finding.cvss.baseScore.toFixed(1)})`,
    );
    if (finding.assets.length) {
      lines.push(`- Assets: ${finding.assets.join(", ")}`);
    }
    if (finding.tags.length) {
      lines.push(`- Tags: ${finding.tags.map((tag) => `#${tag}`).join(" ")}`);
    }
    if (finding.summary) {
      lines.push("");
      lines.push(finding.summary);
    }
    if (finding.evidence.length) {
      lines.push("");
      lines.push("### Evidence");
      for (const item of finding.evidence) {
        lines.push(
          `- [${item.kind}] ${item.label}${item.caption ? `: ${item.caption}` : ""}`,
        );
      }
    }
    if (finding.reproduction.length) {
      lines.push("");
      lines.push("### Reproduction");
      for (const step of [...finding.reproduction].sort(
        (a, b) => a.order - b.order,
      )) {
        lines.push(`${step.order}. ${step.action}`);
      }
    }
    if (finding.remediation.length) {
      lines.push("");
      lines.push("### Remediation");
      for (const step of finding.remediation) {
        lines.push(`- [${step.state}] ${step.title}`);
      }
    }
    lines.push("");
  }
  return lines.join("\n");
}

export function findingsToCsv(findings: Finding[]): string {
  const header = [
    "key",
    "title",
    "severity",
    "state",
    "confidence",
    "cvss",
    "assignee",
    "tags",
  ];
  const rows = findings.map((finding) =>
    [
      finding.key,
      finding.title,
      finding.severity,
      finding.state,
      finding.confidence,
      finding.cvss.baseScore.toFixed(1),
      finding.assignee,
      finding.tags.join("|"),
    ]
      .map(csvEscape)
      .join(","),
  );
  return [header.join(","), ...rows].join("\n");
}

export class FindingStudioClient {
  private readonly requestFn: (request: Request) => Promise<Response>;
  private readonly useRequest: boolean;
  private readonly version: string;
  private readonly store = new Map<string, Finding>();
  private readonly etags = new Map<string, string>();
  private counter = 0;
  private sequence = 0;

  constructor(options: FindingClientOptions = {}) {
    this.requestFn =
      options.request ??
      (() => Promise.resolve(new Response("{}", { status: 200 })));
    this.useRequest = Boolean(options.request);
    this.version = options.version ?? "v6";
    for (const finding of options.seed ?? []) {
      this.store.set(finding.id, cloneFinding(finding));
    }
  }

  private nextRequestId(): string {
    this.counter += 1;
    return `${this.version}-${String(this.counter).padStart(6, "0")}`;
  }

  private nextSequence(): string {
    this.sequence += 1;
    return String(this.sequence).padStart(5, "0");
  }

  private meta(
    page = 1,
    perPage = 50,
    total = this.store.size,
    etag = "",
  ): ApiMeta {
    return {
      requestId: this.nextRequestId(),
      page,
      perPage,
      total,
      etag: etag || `etag-${total}-${this.counter}`,
      version: this.version,
    };
  }

  private failure(
    code: string,
    message: string,
    details: string[],
    status = 400,
  ): LocalResult {
    const body: ApiFailure = {
      error: { code, message, details },
      meta: this.meta(),
    };
    return { status, body };
  }

  private async call<T>(
    method: string,
    path: string,
    body?: unknown,
  ): Promise<ApiEnvelope<T>> {
    let payload: unknown;
    if (this.useRequest) {
      const request = new Request(`local://findings/${path}`, {
        method,
        headers: {
          "content-type": "application/json",
          "x-v6-request-id": this.nextRequestId(),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const response = await this.requestFn(request);
      payload = await response.json();
    } else {
      const result = this.local(method, path, body);
      payload = result.body;
    }
    if (isApiFailure(payload)) {
      const failure = payload as ApiFailure;
      throw new FindingClientError(
        failure.error.code,
        failure.error.message,
        failure.error.details,
      );
    }
    const envelope = payload as ApiEnvelope<T>;
    this.etags.set(path, envelope.meta.etag);
    return envelope;
  }

  private local(method: string, path: string, body: unknown): LocalResult {
    const [route, search = ""] = path.split("?");
    const segments = route.split("/").filter(Boolean);
    if (
      method === "GET" &&
      segments[0] === "findings" &&
      segments.length === 1
    ) {
      return this.localList(parseQueryString(search));
    }
    if (
      method === "POST" &&
      segments[0] === "findings" &&
      segments.length === 1
    ) {
      return this.localCreate(body as CreateFindingInput);
    }
    if (
      method === "GET" &&
      segments[0] === "findings" &&
      segments.length === 2
    ) {
      return this.localGet(segments[1]);
    }
    if (
      method === "PATCH" &&
      segments[0] === "findings" &&
      segments.length === 2
    ) {
      return this.localUpdate(segments[1], body as UpdateFindingInput);
    }
    if (
      method === "POST" &&
      segments[0] === "findings" &&
      segments[2] === "transition"
    ) {
      return this.localTransition(segments[1], body as TransitionInput);
    }
    if (
      method === "GET" &&
      segments[0] === "findings" &&
      segments[2] === "dedupe"
    ) {
      return this.localDedupe(segments[1]);
    }
    if (
      method === "POST" &&
      segments[0] === "dedupe" &&
      segments[1] === "merge"
    ) {
      return this.localMerge(body as DedupeMergeInput);
    }
    if (
      method === "POST" &&
      segments[0] === "cvss" &&
      segments[1] === "preview"
    ) {
      return this.localPreview(body as { vector: string });
    }
    if (method === "POST" && segments[0] === "export") {
      return this.localExport(body as ExportOptions);
    }
    if (method === "GET" && segments[0] === "stats") {
      return this.localStats();
    }
    if (method === "GET" && segments[0] === "meta") {
      return this.localMetaInfo();
    }
    return this.failure("not_found", `No route for ${method} ${path}`, [], 404);
  }

  private localList(query: Partial<FindingQuery>): LocalResult {
    const normalized = normalizeQuery({ ...DEFAULT_QUERY, ...query });
    const all = Array.from(this.store.values());
    const filtered = filterFindings(all, normalized);
    const sorted = sortFindings(
      filtered,
      normalized.sort,
      normalized.direction,
    );
    const page = paginate(sorted, normalized.page, normalized.perPage);
    const data: FindingListResponse = {
      items: page.items.map(toDigest),
      facets: computeFacets(
        normalized.includeArchived
          ? all
          : all.filter((finding) => finding.state !== "archived"),
      ),
      page: {
        page: page.page,
        perPage: normalized.perPage,
        total: page.total,
        pageCount: page.pageCount,
      },
    };
    return {
      status: 200,
      body: {
        data,
        meta: this.meta(page.page, normalized.perPage, page.total),
      } satisfies ApiEnvelope<FindingListResponse>,
    };
  }

  private localGet(id: string): LocalResult {
    const finding = this.store.get(id);
    if (!finding) {
      return this.failure("not_found", `Finding ${id} not found`, [id], 404);
    }
    return {
      status: 200,
      body: { data: cloneFinding(finding), meta: this.meta() },
    };
  }

  private localCreate(input: CreateFindingInput): LocalResult {
    if (!input.title || !input.title.trim()) {
      return this.failure("validation", "Title is required", ["title"]);
    }
    const sequence = this.nextSequence();
    const id = `fnd-${sequence}`;
    const key = `F-${sequence}`;
    const finding = createFinding({
      id,
      key,
      title: input.title.trim(),
      summary: input.summary,
      description: input.description,
      severity: input.severity,
      confidence: input.confidence,
      vector: input.vector,
      tags: input.tags,
      assets: input.assets,
      cwe: input.cwe,
      cve: input.cve,
      assignee: input.assignee,
      reporter: input.reporter,
      dedupeKey: input.dedupeKey,
    });
    this.store.set(id, finding);
    return {
      status: 201,
      body: { data: cloneFinding(finding), meta: this.meta() },
    };
  }

  private localUpdate(id: string, input: UpdateFindingInput): LocalResult {
    const finding = this.store.get(id);
    if (!finding) {
      return this.failure("not_found", `Finding ${id} not found`, [id], 404);
    }
    if (
      typeof input.revision === "number" &&
      input.revision !== finding.revision
    ) {
      return this.failure(
        "conflict",
        "Finding changed since it was loaded",
        [`expected ${finding.revision}, got ${input.revision}`],
        409,
      );
    }
    const updated: Finding = {
      ...finding,
      ...input.patch,
      cvss: input.patch.severity
        ? { ...finding.cvss, severity: input.patch.severity }
        : finding.cvss,
      updatedAt: nowIso(),
      revision: finding.revision + 1,
    };
    this.store.set(id, updated);
    return {
      status: 200,
      body: { data: cloneFinding(updated), meta: this.meta() },
    };
  }

  private localTransition(id: string, input: TransitionInput): LocalResult {
    const finding = this.store.get(id);
    if (!finding) {
      return this.failure("not_found", `Finding ${id} not found`, [id], 404);
    }
    if (input.revision !== finding.revision) {
      return this.failure("conflict", "Finding revision mismatch", [], 409);
    }
    const result = evaluateTransition(finding, input.to);
    if (!result.ok) {
      return this.failure("workflow", result.message, result.blockers, 422);
    }
    const updated: Finding = {
      ...finding,
      state: input.to,
      updatedAt: nowIso(),
      revision: finding.revision + 1,
    };
    this.store.set(id, updated);
    return {
      status: 200,
      body: { data: cloneFinding(updated), meta: this.meta() },
    };
  }

  private localDedupe(id: string): LocalResult {
    const finding = this.store.get(id);
    if (!finding) {
      return this.failure("not_found", `Finding ${id} not found`, [id], 404);
    }
    const candidates: DedupeCandidate[] = suggestDedupe(
      finding,
      Array.from(this.store.values()),
    );
    return {
      status: 200,
      body: { data: candidates, meta: this.meta() },
    };
  }

  private localMerge(input: DedupeMergeInput): LocalResult {
    const findings = Array.from(this.store.values());
    const merged = mergeDuplicates(
      findings,
      input.primaryId,
      input.duplicateIds,
      input.keepEvidence,
    );
    for (const duplicateId of merged.result.mergedIds) {
      this.store.delete(duplicateId);
    }
    const primary = merged.findings.find(
      (finding) => finding.id === input.primaryId,
    );
    if (primary) this.store.set(primary.id, primary);
    const data: DedupeMergeResult = merged.result;
    return {
      status: 200,
      body: { data, meta: this.meta() },
    };
  }

  private localPreview(body: { vector: string }): LocalResult {
    const score = parseVector(body.vector);
    const data: CvssPreviewResponse = {
      score,
      explanation: explainScore(score),
    };
    return {
      status: 200,
      body: { data, meta: this.meta() },
    };
  }

  private localExport(options: ExportOptions): LocalResult {
    const findings = Array.from(this.store.values()).filter(
      (finding) =>
        SEVERITY_WEIGHT[finding.severity] >=
        SEVERITY_WEIGHT[options.severityFloor],
    );
    let content: string;
    let extension: string;
    if (options.format === "markdown") {
      content = findingsToMarkdown(findings);
      extension = "md";
    } else if (options.format === "csv") {
      content = findingsToCsv(findings);
      extension = "csv";
    } else {
      content = findingsToJson(findings);
      extension = "json";
    }
    const data: ExportResult = {
      format: options.format,
      filename: `findings-${new Date().toISOString().slice(0, 10)}.${extension}`,
      content,
      byteLength: new TextEncoder().encode(content).length,
      findingCount: findings.length,
    };
    return {
      status: 200,
      body: { data, meta: this.meta() },
    };
  }

  private localStats(): LocalResult {
    const data: StudioStats = computeStats(Array.from(this.store.values()));
    return {
      status: 200,
      body: { data, meta: this.meta() },
    };
  }

  private localMetaInfo(): LocalResult {
    const all = Array.from(this.store.values());
    const data = {
      count: all.length,
      severity: computeStats(all).bySeverity,
      dedupeKeys: all.map((finding) => dedupeKeyForFinding(finding)),
    };
    return {
      status: 200,
      body: { data, meta: this.meta() },
    };
  }

  async list(
    query: Partial<FindingQuery> = {},
  ): Promise<ApiEnvelope<FindingListResponse>> {
    const params = new URLSearchParams();
    if (query.text) params.set("text", query.text);
    if (query.states?.length) params.set("states", query.states.join(","));
    if (query.severities?.length) {
      params.set("severities", query.severities.join(","));
    }
    if (query.confidences?.length) {
      params.set("confidences", query.confidences.join(","));
    }
    if (query.tags?.length) params.set("tags", query.tags.join(","));
    if (query.assignee) params.set("assignee", query.assignee);
    if (query.dedupeKey) params.set("dedupeKey", query.dedupeKey);
    if (query.sort) params.set("sort", query.sort);
    if (query.direction) params.set("direction", query.direction);
    if (query.page) params.set("page", String(query.page));
    if (query.perPage) params.set("perPage", String(query.perPage));
    if (query.includeArchived) params.set("includeArchived", "true");
    const search = params.toString();
    return this.call<FindingListResponse>(
      "GET",
      search ? `findings?${search}` : "findings",
    );
  }

  async get(id: string): Promise<ApiEnvelope<Finding>> {
    return this.call<Finding>("GET", `findings/${id}`);
  }

  async create(input: CreateFindingInput): Promise<ApiEnvelope<Finding>> {
    return this.call<Finding>("POST", "findings", input);
  }

  async update(input: UpdateFindingInput): Promise<ApiEnvelope<Finding>> {
    return this.call<Finding>("PATCH", `findings/${input.id}`, input);
  }

  async transition(input: TransitionInput): Promise<ApiEnvelope<Finding>> {
    return this.call<Finding>("POST", `findings/${input.id}/transition`, input);
  }

  async dedupe(id: string): Promise<ApiEnvelope<DedupeCandidate[]>> {
    return this.call<DedupeCandidate[]>("GET", `findings/${id}/dedupe`);
  }

  async merge(
    input: DedupeMergeInput,
  ): Promise<ApiEnvelope<DedupeMergeResult>> {
    return this.call<DedupeMergeResult>("POST", "dedupe/merge", input);
  }

  async preview(vector: string): Promise<ApiEnvelope<CvssPreviewResponse>> {
    return this.call<CvssPreviewResponse>("POST", "cvss/preview", { vector });
  }

  async export(options: ExportOptions): Promise<ApiEnvelope<ExportResult>> {
    return this.call<ExportResult>("POST", "export", options);
  }

  async stats(): Promise<ApiEnvelope<StudioStats>> {
    return this.call<StudioStats>("GET", "stats");
  }

  async metaInfo(): Promise<
    ApiEnvelope<{
      count: number;
      severity: Record<Severity, number>;
      dedupeKeys: string[];
    }>
  > {
    return this.call("GET", "meta");
  }

  async score(input: {
    vector?: string;
    metrics?: Partial<Finding["cvss"]["metrics"]>;
  }): Promise<ApiEnvelope<CvssPreviewResponse>> {
    const score = scoreFromInput(input);
    return {
      data: { score, explanation: explainScore(score) },
      meta: this.meta(),
    };
  }

  etagFor(path: string): string | undefined {
    return this.etags.get(path);
  }

  snapshot(): Finding[] {
    return Array.from(this.store.values()).map(cloneFinding);
  }
}
