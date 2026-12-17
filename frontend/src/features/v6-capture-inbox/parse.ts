/**
 * Span-aware parsing and deterministic classification.
 *
 * This mirrors the Python parser phases: code blocks claim regions first, then
 * flags, URLs, credentials, hashes and IP addresses, and finally the unclaimed
 * fragments of every line become free notes. A `ClaimSet` guarantees a
 * character is classified at most once.
 */

import {
  CaptureKind,
  HashAlgorithm,
  IpScope,
  KIND_PRIORITY,
  MAX_FLAG_LENGTH,
  MAX_TEXT_LENGTH,
  MAX_URL_LENGTH,
  hashAlgorithmForLength,
  maskSecret,
  normalizeNewlines,
  type Candidate,
  type Classification,
  type CodeSnippet,
  type CredentialPair,
  type FlagToken,
  type HashToken,
  type IpToken,
  type ShapeScore,
  type Span,
  type UrlParts,
} from "./types";

export const URL_SCHEMES: readonly string[] = ["http", "https", "ftp"];
export const KNOWN_FLAG_PREFIXES: ReadonlySet<string> = new Set([
  "flag",
  "ctf",
  "htb",
  "thm",
  "picoctf",
  "ductf",
  "corctf",
  "dice",
  "idek",
  "buckeye",
  "uiuctf",
  "tjctf",
  "amateursctf",
  "nite",
  "sekai",
  "hxp",
  "zer0pts",
  "asis",
  "balsn",
  "justctf",
  "wctf",
  "snyk",
  "csr",
  "ping",
  "maple",
  "snake",
  "grey",
  "ecw",
  "qwb",
  "hitcon",
  "bsides",
  "irisctf",
  "lactf",
  "dctf",
  "vsctf",
  "udctf",
  "sunshine",
  "wolvctf",
  "bronco",
]);
const TRAILING_URL_PUNCTUATION = ".,;:!?)]}>'\"`";
const MIN_NOTE_SEGMENT = 2;
const MAX_INDENTED_LINES = 80;

const URL_PATTERN =
  /^(https?|ftp):\/\/([^/?#]+)([^?#]*)(?:\?([^#]*))?(?:#(.*))?$/i;
const URL_SCAN = /\b(?:https?|ftp):\/\/[^\s<>"'`]+/gi;
const FLAG_SCAN = /\b([A-Za-z][A-Za-z0-9_]{0,31})\{([^{}\r\n]{0,256})\}/g;
const HEX_TOKEN =
  /(?<![0-9A-Za-z])(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32})(?![0-9A-Za-z])/g;
const IPV4_TOKEN = /(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])/g;
const IPV6_TOKEN =
  /(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}(?![\w:])/g;
const KV_PATTERN =
  /\b(user(?:name)?|login|pass(?:word|wd)?|password|passwd|pwd|secret|token|api[_-]?key)\s*[:=]\s*([^\s,;&]+)/gi;
const PAIR_PATTERN = /^([A-Za-z0-9._@+-]{1,64}):([^\s:]{3,128})$/;
const FENCE_OPEN = /^ {0,3}(`{3,}|~{3,})[ \t]*([A-Za-z0-9_+.-]*)[ \t]*$/;
const FENCE_CLOSE = /^ {0,3}(`{3,}|~{3,})[ \t]*$/;

const CODE_KEYWORDS = [
  "def ",
  "class ",
  "import ",
  "from ",
  "return ",
  "function ",
  "const ",
  "let ",
  "var ",
  "#include",
  "```",
  ">>> ",
  "$ ",
  "sudo ",
  "SELECT ",
  "curl ",
  "python",
  "bash",
];

export class ClaimSet {
  private readonly claimed: Span[] = [];

  spans(): readonly Span[] {
    return [...this.claimed].sort((left, right) => left.start - right.start);
  }

  isClaimed(span: Span): boolean {
    return this.claimed.some((existing) => overlaps(existing, span));
  }

  tryClaim(span: Span): boolean {
    if (span.end <= span.start || this.isClaimed(span)) return false;
    this.claimed.push(span);
    return true;
  }
}

export function overlaps(left: Span, right: Span): boolean {
  return left.start < right.end && right.start < left.end;
}

export function linesWithOffsets(text: string): Array<[number, string]> {
  const lines: Array<[number, string]> = [];
  let offset = 0;
  for (const line of text.split("\n")) {
    lines.push([offset, line.replace(/\r$/, "")]);
    offset += line.length + 1;
  }
  return lines;
}

export function parseUrl(raw: string): UrlParts | null {
  const text = raw.trim();
  if (!text || text.length > MAX_URL_LENGTH || /\s/.test(text)) return null;
  const match = URL_PATTERN.exec(text);
  if (!match) return null;
  const scheme = match[1].toLowerCase();
  let authority = match[2];
  const at = authority.lastIndexOf("@");
  if (at >= 0) authority = authority.slice(at + 1);
  let host = authority;
  let port: number | null = null;
  const portMatch = /^(.*):(\d{1,5})$/.exec(authority);
  if (portMatch) {
    host = portMatch[1];
    port = Number(portMatch[2]);
    if (!(port > 0 && port < 65536)) return null;
  } else if (
    authority.includes(":") &&
    !(authority.startsWith("[") && authority.endsWith("]"))
  ) {
    return null;
  }
  host = host.toLowerCase();
  if (host.startsWith("[") && host.endsWith("]")) host = host.slice(1, -1);
  if (!host) return null;
  return {
    raw: text,
    scheme,
    host,
    port,
    path: match[3] ?? "",
    query: match[4] ?? "",
    fragment: match[5] ?? "",
  };
}

export function flagIssue(body: string): string {
  if (!body) return "flag body is empty";
  if (body.length > MAX_FLAG_LENGTH) return "flag body is too long";
  if (/\s/.test(body)) return "flag body contains whitespace";
  if ([...body].some((character) => !/[\x20-\x7e]/.test(character))) {
    return "flag body contains non-printable characters";
  }
  return "";
}

export function parseFlag(raw: string): FlagToken | null {
  const text = raw.trim();
  const match = /^([A-Za-z][A-Za-z0-9_]{0,31})\{([^{}\r\n]*)\}$/.exec(text);
  if (!match) return null;
  const prefix = match[1];
  const body = match[2];
  const lowered = prefix.toLowerCase();
  if (!KNOWN_FLAG_PREFIXES.has(lowered) && !lowered.endsWith("ctf")) {
    return null;
  }
  const issue = flagIssue(body);
  return { raw: text, prefix, body, valid: issue === "", issue };
}

export function parseHash(raw: string): HashToken | null {
  const text = raw.trim();
  if (!text || !/^[0-9a-fA-F]+$/.test(text)) return null;
  const algorithm = hashAlgorithmForLength(text.length);
  if (!algorithm) return null;
  return { raw: text, algorithm, value: text.toLowerCase() };
}

export function scopeForIpv4(octets: readonly number[]): IpScope {
  const [first, second] = octets;
  if (first === 127) return IpScope.LOOPBACK;
  if (first === 169 && second === 254) return IpScope.LINK_LOCAL;
  if (first >= 224 && first <= 239) return IpScope.MULTICAST;
  if (first === 0) return IpScope.RESERVED;
  if (
    first === 10 ||
    (first === 172 && second >= 16 && second <= 31) ||
    (first === 192 && second === 168)
  ) {
    return IpScope.PRIVATE;
  }
  if (first >= 240) return IpScope.RESERVED;
  return IpScope.PUBLIC;
}

export function parseIpv4(raw: string): IpToken | null {
  const text = raw.trim();
  const parts = text.split(".");
  if (parts.length !== 4) return null;
  const octets: number[] = [];
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return null;
    const value = Number(part);
    if (value > 255) return null;
    octets.push(value);
  }
  return {
    raw: text,
    address: octets.join("."),
    version: 4,
    scope: scopeForIpv4(octets),
  };
}

function ipv6Scope(text: string): IpScope {
  if (text === "::1") return IpScope.LOOPBACK;
  if (text === "::") return IpScope.RESERVED;
  if (text.startsWith("fe80")) return IpScope.LINK_LOCAL;
  if (text.startsWith("ff")) return IpScope.MULTICAST;
  if (text.startsWith("fc") || text.startsWith("fd")) return IpScope.PRIVATE;
  if (text.startsWith("2001:db8")) return IpScope.RESERVED;
  return IpScope.PUBLIC;
}

export function parseIpv6(raw: string): IpToken | null {
  const text = raw.trim().toLowerCase();
  if (!text.includes(":")) return null;
  const halves = text.split("::");
  if (halves.length > 2) return null;
  const groups = (part: string): string[] => (part ? part.split(":") : []);
  const head = groups(halves[0]);
  const tail = halves.length === 2 ? groups(halves[1]) : [];
  const all = [...head, ...tail];
  if (!all.every((group) => /^[0-9a-f]{1,4}$/.test(group))) return null;
  const total = all.length;
  if (halves.length === 2 ? total > 7 : total !== 8) return null;
  if (halves.length === 2 && total === 0 && text !== "::") return null;
  return {
    raw: text,
    address: text,
    version: 6,
    scope: ipv6Scope(text),
  };
}

export function parseIp(raw: string): IpToken | null {
  return parseIpv4(raw) ?? parseIpv6(raw);
}

export function isIpText(text: string): boolean {
  return parseIp(text) !== null;
}

export function parseCodeBlock(
  raw: string,
  language = "",
  fenced = true,
  closed = true,
): CodeSnippet {
  const lines = normalizeNewlines(raw)
    .split("\n")
    .filter((line) => line.trim());
  return {
    raw,
    language: (language || "text").toLowerCase(),
    fenced,
    closed,
    lineCount: lines.length,
  };
}

export function dedent(lines: readonly string[]): string {
  const indents = lines
    .filter((line) => line.trim())
    .map((line) => line.length - line.trimStart().length);
  const cut = indents.length ? Math.min(...indents) : 0;
  return lines
    .map((line) => (line.trim() ? line.slice(cut) : ""))
    .join("\n")
    .replace(/^\n+|\n+$/g, "");
}

export function looksLikeCode(line: string): boolean {
  const stripped = line.trim();
  if (!stripped) return false;
  if (CODE_KEYWORDS.some((keyword) => stripped.startsWith(keyword))) {
    return true;
  }
  if (/[;{}]|=>|\(\)|\)\s*;?$/.test(stripped)) return true;
  if (/^[\w.[\]]+\s*\(.*\)\s*;?$/.test(stripped)) return true;
  return (
    /^(def|class|if|for|while|else|elif|try|except|with)\b/.test(stripped) &&
    stripped.endsWith(":")
  );
}

export function isFencedText(text: string): boolean {
  const first = normalizeNewlines(text).split("\n")[0];
  return FENCE_OPEN.test(first);
}

export function parseCredentialLine(line: string): CredentialPair[] {
  const text = line.trim();
  if (!text || text.includes("\n")) return [];
  KV_PATTERN.lastIndex = 0;
  const matches: Array<{
    key: string;
    value: string;
    start: number;
    end: number;
  }> = [];
  let match = KV_PATTERN.exec(text);
  while (match) {
    matches.push({
      key: match[1].toLowerCase(),
      value: match[2],
      start: match.index,
      end: match.index + match[0].length,
    });
    match = KV_PATTERN.exec(text);
  }
  if (matches.length) {
    let identity = "";
    let secret = "";
    for (const entry of matches) {
      if (entry.key.startsWith("user") || entry.key === "login") {
        identity = entry.value;
      } else if (entry.value) {
        secret = entry.value;
      }
    }
    if (!secret) return [];
    const first = matches[0];
    const last = matches[matches.length - 1];
    return [
      {
        raw: text.slice(first.start, last.end),
        identity,
        secret,
        source: "key-value",
      },
    ];
  }
  const pair = PAIR_PATTERN.exec(text);
  if (!pair) return [];
  const left = pair[1];
  const right = pair[2];
  if (
    URL_SCHEMES.includes(left.toLowerCase()) ||
    left.toLowerCase() === "localhost"
  ) {
    return [];
  }
  if (
    /^\d+$/.test(right) &&
    (isIpText(left) || left.includes(".") || right.length <= 5)
  ) {
    return [];
  }
  return [{ raw: text, identity: left, secret: right, source: "pair" }];
}

function classification(
  kind: CaptureKind,
  score: number,
  evidence: readonly string[],
): Classification {
  return { kind, score, evidence, alternatives: [] };
}

function metadataFor(parts: UrlParts): Record<string, string> {
  return {
    url: parts.raw,
    raw: parts.raw,
    scheme: parts.scheme,
    host: parts.host,
    port: parts.port === null ? "" : String(parts.port),
    path: parts.path,
    query: parts.query,
    fragment: parts.fragment,
  };
}

export function extractCodeBlocks(text: string, claims: ClaimSet): Candidate[] {
  const candidates: Candidate[] = [];
  const lines = linesWithOffsets(text);
  let index = 0;
  while (index < lines.length) {
    const [offset, line] = lines[index];
    const opener = FENCE_OPEN.exec(line);
    const lineSpan = { start: offset, end: offset + line.length };
    if (!opener || claims.isClaimed(lineSpan)) {
      index += 1;
      continue;
    }
    const fence = opener[1];
    const marker = fence[0];
    const language = opener[2] || "text";
    const content: string[] = [];
    let closing: number | null = null;
    let cursor = index + 1;
    while (cursor < lines.length) {
      const closer = FENCE_CLOSE.exec(lines[cursor][1]);
      if (
        closer &&
        closer[1][0] === marker &&
        closer[1].length >= fence.length
      ) {
        closing = cursor;
        break;
      }
      content.push(lines[cursor][1]);
      cursor += 1;
    }
    const last = closing ?? lines.length - 1;
    const span = { start: offset, end: lines[last][0] + lines[last][1].length };
    const body = content.join("\n").replace(/\s+$/, "");
    if (body.trim() && claims.tryClaim(span)) {
      const closed = closing !== null;
      const snippet = parseCodeBlock(body, language, true, closed);
      candidates.push({
        span,
        text: body,
        classification: classification(CaptureKind.CODE, closed ? 92 : 68, [
          `fence:${marker}`,
          `language:${snippet.language}`,
          `lines:${snippet.lineCount}`,
          ...(closed ? [] : ["unclosed"]),
        ]),
        metadata: {
          language: snippet.language,
          fenced: "true",
          closed: closed ? "true" : "false",
          lines: String(snippet.lineCount),
        },
      });
    }
    index = last + 1;
  }

  index = 0;
  while (index < lines.length) {
    const [offset, line] = lines[index];
    const lineSpan = { start: offset, end: offset + line.length };
    if (claims.isClaimed(lineSpan) || !line.trim()) {
      index += 1;
      continue;
    }
    if (!line.startsWith("    ") && !line.startsWith("\t")) {
      index += 1;
      continue;
    }
    const block: string[] = [];
    const start = offset;
    let end = offset + line.length;
    let cursor = index;
    while (cursor < lines.length && cursor - index < MAX_INDENTED_LINES) {
      const [candidateOffset, candidateLine] = lines[cursor];
      if (!candidateLine.trim()) {
        block.push("");
        cursor += 1;
        continue;
      }
      if (
        !candidateLine.startsWith("    ") &&
        !candidateLine.startsWith("\t")
      ) {
        break;
      }
      const candidateSpan = {
        start: candidateOffset,
        end: candidateOffset + candidateLine.length,
      };
      if (claims.isClaimed(candidateSpan)) break;
      block.push(candidateLine);
      end = candidateOffset + candidateLine.length;
      cursor += 1;
    }
    while (block.length && !block[block.length - 1].trim()) block.pop();
    const body = dedent(block);
    const nonBlank = block.filter((entry) => entry.trim());
    const span = { start, end };
    if (
      body.trim() &&
      (nonBlank.length >= 2 || looksLikeCode(body)) &&
      claims.tryClaim(span)
    ) {
      const snippet = parseCodeBlock(body, "", false, true);
      candidates.push({
        span,
        text: body,
        classification: classification(
          CaptureKind.CODE,
          60 + (looksLikeCode(body) ? 4 : 0),
          ["indented", `lines:${snippet.lineCount}`],
        ),
        metadata: {
          language: "text",
          fenced: "false",
          closed: "true",
          lines: String(snippet.lineCount),
        },
      });
    }
    index = Math.max(cursor, index + 1);
  }
  return candidates;
}

export function extractFlags(text: string, claims: ClaimSet): Candidate[] {
  const candidates: Candidate[] = [];
  FLAG_SCAN.lastIndex = 0;
  let match = FLAG_SCAN.exec(text);
  while (match) {
    const span = { start: match.index, end: match.index + match[0].length };
    if (!claims.isClaimed(span)) {
      const token = parseFlag(match[0]);
      if (token && claims.tryClaim(span)) {
        const evidence = [
          `prefix:${token.prefix}`,
          `body:${token.body.length}`,
        ];
        if (!token.valid) evidence.push(token.issue);
        candidates.push({
          span,
          text: token.raw,
          classification: classification(
            CaptureKind.FLAG,
            token.valid ? 95 : 70,
            evidence,
          ),
          metadata: {
            prefix: token.prefix,
            body: token.body,
            valid: token.valid ? "true" : "false",
            issue: token.issue,
          },
        });
      }
    }
    match = FLAG_SCAN.exec(text);
  }
  return candidates;
}

function trimUrl(text: string): string {
  let trimmed = text;
  while (
    trimmed &&
    TRAILING_URL_PUNCTUATION.includes(trimmed[trimmed.length - 1])
  ) {
    const last = trimmed[trimmed.length - 1];
    if (
      last === ")" &&
      (trimmed.match(/\(/g)?.length ?? 0) >= (trimmed.match(/\)/g)?.length ?? 0)
    ) {
      break;
    }
    trimmed = trimmed.slice(0, -1);
  }
  return trimmed;
}

export function extractUrls(text: string, claims: ClaimSet): Candidate[] {
  const candidates: Candidate[] = [];
  URL_SCAN.lastIndex = 0;
  let match = URL_SCAN.exec(text);
  while (match) {
    const raw = trimUrl(match[0]);
    const span = { start: match.index, end: match.index + raw.length };
    if (raw && !claims.isClaimed(span)) {
      const parts = parseUrl(raw);
      if (parts && claims.tryClaim(span)) {
        const score =
          90 +
          (["https", "ftps", "sftp"].includes(parts.scheme) ? 5 : 0) +
          (!["", "/"].includes(parts.path) ? 3 : 0);
        candidates.push({
          span,
          text: parts.raw,
          classification: classification(
            CaptureKind.URL,
            Math.min(score, 100),
            [`scheme:${parts.scheme}`, `host:${parts.host}`],
          ),
          metadata: metadataFor(parts),
        });
      }
    }
    match = URL_SCAN.exec(text);
  }
  return candidates;
}

export function extractCredentials(
  text: string,
  claims: ClaimSet,
): Candidate[] {
  const candidates: Candidate[] = [];
  for (const [offset, line] of linesWithOffsets(text)) {
    if (
      !line.trim() ||
      claims.isClaimed({ start: offset, end: offset + line.length })
    ) {
      continue;
    }
    for (const pair of parseCredentialLine(line)) {
      let position = line.indexOf(pair.raw);
      if (position < 0) position = line.length - line.trimStart().length;
      const span = {
        start: offset + position,
        end: offset + position + pair.raw.length,
      };
      if (claims.isClaimed(span) || !claims.tryClaim(span)) continue;
      candidates.push({
        span,
        text: pair.raw,
        classification: classification(
          CaptureKind.CREDENTIAL,
          pair.source === "key-value" ? 70 : 64,
          [`source:${pair.source}`, `secret:${pair.secret.length}`],
        ),
        metadata: {
          identity: pair.identity,
          masked: maskSecret(pair.secret),
          source: pair.source,
          secret_length: String(pair.secret.length),
        },
      });
    }
  }
  return candidates;
}

export function extractHashes(text: string, claims: ClaimSet): Candidate[] {
  const candidates: Candidate[] = [];
  HEX_TOKEN.lastIndex = 0;
  let match = HEX_TOKEN.exec(text);
  while (match) {
    const span = { start: match.index, end: match.index + match[0].length };
    if (!claims.isClaimed(span)) {
      const token = parseHash(match[0]);
      if (token && claims.tryClaim(span)) {
        candidates.push({
          span,
          text: token.raw,
          classification: classification(
            CaptureKind.HASH,
            token.algorithm === HashAlgorithm.SHA256 ? 90 : 84,
            [`algorithm:${token.algorithm}`, `length:${token.value.length}`],
          ),
          metadata: {
            algorithm: token.algorithm,
            value: token.value,
            short: token.value.slice(0, 12),
          },
        });
      }
    }
    match = HEX_TOKEN.exec(text);
  }
  return candidates;
}

export function extractIps(text: string, claims: ClaimSet): Candidate[] {
  const candidates: Candidate[] = [];
  for (const pattern of [IPV4_TOKEN, IPV6_TOKEN]) {
    pattern.lastIndex = 0;
    let match = pattern.exec(text);
    while (match) {
      const span = { start: match.index, end: match.index + match[0].length };
      if (!claims.isClaimed(span)) {
        const token = parseIp(match[0]);
        if (token && claims.tryClaim(span)) {
          candidates.push({
            span,
            text: token.raw,
            classification: classification(
              CaptureKind.IP,
              token.version === 4 ? 86 : 88,
              [`ipv${token.version}`, `scope:${token.scope}`],
            ),
            metadata: {
              address: token.address,
              version: String(token.version),
              scope: token.scope,
            },
          });
        }
      }
      match = pattern.exec(text);
    }
  }
  return candidates;
}

export function lineSegments(
  offset: number,
  line: string,
  claims: ClaimSet,
): Span[] {
  const lineSpan = { start: offset, end: offset + line.length };
  const cuts: Span[] = [];
  for (const claimed of claims.spans()) {
    if (!overlaps(claimed, lineSpan)) continue;
    const start = Math.max(claimed.start, lineSpan.start) - offset;
    const end = Math.min(claimed.end, lineSpan.end) - offset;
    if (end > start) cuts.push({ start, end });
  }
  cuts.sort((left, right) => left.start - right.start);
  const segments: Span[] = [];
  let cursor = 0;
  for (const cut of cuts) {
    if (cut.start > cursor) segments.push({ start: cursor, end: cut.start });
    cursor = Math.max(cursor, cut.end);
  }
  if (cursor < line.length) segments.push({ start: cursor, end: line.length });
  return segments;
}

export function extractNotes(text: string, claims: ClaimSet): Candidate[] {
  const noteLines: Array<{
    index: number;
    start: number;
    end: number;
    text: string;
  }> = [];
  const lines = linesWithOffsets(text);
  lines.forEach(([offset, line], index) => {
    if (!line.trim()) {
      noteLines.push({ index, start: offset, end: offset, text: "" });
      return;
    }
    const pieces: string[] = [];
    let start: number | null = null;
    let end = offset;
    for (const segment of lineSegments(offset, line, claims)) {
      const raw = line.slice(segment.start, segment.end);
      const stripped = raw.trim();
      if (stripped.length < MIN_NOTE_SEGMENT || !/[A-Za-z0-9]/.test(stripped)) {
        continue;
      }
      pieces.push(stripped);
      if (start === null) {
        start = offset + segment.start + (raw.length - raw.trimStart().length);
      }
      end = offset + segment.end - (raw.length - raw.trimEnd().length);
    }
    if (pieces.length && start !== null) {
      noteLines.push({ index, start, end, text: pieces.join(" ") });
    } else {
      noteLines.push({ index, start: offset, end: offset, text: "" });
    }
  });
  const candidates: Candidate[] = [];
  let group: typeof noteLines = [];
  const flush = (): void => {
    if (!group.length) return;
    const content = group.map((entry) => entry.text).join("\n");
    const span = { start: group[0].start, end: group[group.length - 1].end };
    candidates.push({
      span,
      text: content,
      classification: classification(
        CaptureKind.NOTE,
        30 + Math.min(10, group.length),
        [`lines:${group.length}`, "fallback"],
      ),
      metadata: { lines: String(group.length) },
    });
    group = [];
  };
  for (const entry of [
    ...noteLines,
    { index: -2, start: 0, end: 0, text: "" },
  ]) {
    const contiguous =
      group.length > 0 &&
      Boolean(entry.text) &&
      entry.index === group[group.length - 1].index + 1;
    if (group.length && !contiguous) flush();
    if (entry.text) group.push(entry);
  }
  return candidates;
}

export function sortCandidates(candidates: readonly Candidate[]): Candidate[] {
  return [...candidates].sort((left, right) => {
    if (left.span.start !== right.span.start)
      return left.span.start - right.span.start;
    const leftLength = left.span.end - left.span.start;
    const rightLength = right.span.end - right.span.start;
    if (leftLength !== rightLength) return rightLength - leftLength;
    if (left.classification.kind !== right.classification.kind) {
      return (
        KIND_PRIORITY[left.classification.kind] -
        KIND_PRIORITY[right.classification.kind]
      );
    }
    if (left.classification.kind === right.classification.kind) return 0;
    return left.classification.kind < right.classification.kind ? -1 : 1;
  });
}

export function extractCandidates(text: string): Candidate[] {
  if (typeof text !== "string")
    throw new Error("Capture text must be a string");
  if (text.length > MAX_TEXT_LENGTH) {
    throw new Error(`Capture text exceeds ${MAX_TEXT_LENGTH} characters`);
  }
  if (!text.trim()) return [];
  const claims = new ClaimSet();
  return sortCandidates([
    ...extractCodeBlocks(text, claims),
    ...extractFlags(text, claims),
    ...extractUrls(text, claims),
    ...extractCredentials(text, claims),
    ...extractHashes(text, claims),
    ...extractIps(text, claims),
    ...extractNotes(text, claims),
  ]);
}

export function rankShapes(shapes: readonly ShapeScore[]): ShapeScore[] {
  return [...shapes].sort(compareShapes);
}

export function compareShapes(left: ShapeScore, right: ShapeScore): number {
  if (left.score !== right.score) return right.score - left.score;
  const priority = KIND_PRIORITY[left.kind] - KIND_PRIORITY[right.kind];
  if (priority !== 0) return priority;
  return left.kind < right.kind ? -1 : left.kind > right.kind ? 1 : 0;
}

export function breakTie(shapes: readonly ShapeScore[]): ShapeScore | null {
  if (!shapes.length) return null;
  return shapes.reduce((winner, candidate) =>
    compareShapes(candidate, winner) < 0 ? candidate : winner,
  );
}

export function shapeScores(text: string): ShapeScore[] {
  const raw = text.trim();
  if (!raw) return [];
  const scores: ShapeScore[] = [];
  const flag = parseFlag(raw);
  if (flag) {
    const evidence = [`prefix:${flag.prefix}`, `body:${flag.body.length}`];
    if (!flag.valid) evidence.push(flag.issue);
    scores.push({
      kind: CaptureKind.FLAG,
      score: flag.valid ? 95 : 70,
      evidence,
    });
  }
  const url = parseUrl(raw);
  if (url) {
    const score =
      90 +
      (["https", "ftps", "sftp"].includes(url.scheme) ? 5 : 0) +
      (!["", "/"].includes(url.path) ? 3 : 0);
    scores.push({
      kind: CaptureKind.URL,
      score: Math.min(score, 100),
      evidence: [`scheme:${url.scheme}`, `host:${url.host}`],
    });
  }
  const hashed = parseHash(raw);
  if (hashed) {
    scores.push({
      kind: CaptureKind.HASH,
      score: hashed.algorithm === HashAlgorithm.SHA256 ? 90 : 84,
      evidence: [
        `algorithm:${hashed.algorithm}`,
        `length:${hashed.value.length}`,
      ],
    });
  }
  const address = parseIp(raw);
  if (address) {
    scores.push({
      kind: CaptureKind.IP,
      score: address.version === 4 ? 86 : 88,
      evidence: [`ipv${address.version}`, `scope:${address.scope}`],
    });
  }
  if (isFencedText(raw) || looksLikeCode(raw)) {
    scores.push({
      kind: CaptureKind.CODE,
      score: 84,
      evidence: ["code-shape"],
    });
  }
  const credentials = parseCredentialLine(raw);
  if (credentials.length) {
    scores.push({
      kind: CaptureKind.CREDENTIAL,
      score: 66,
      evidence: [`source:${credentials[0].source}`],
    });
  }
  if (!scores.length) {
    scores.push({ kind: CaptureKind.NOTE, score: 30, evidence: ["fallback"] });
  }
  return rankShapes(scores);
}

export function classifyText(text: string): Classification {
  if (typeof text !== "string") throw new Error("Text must be a string");
  const shapes = shapeScores(text);
  const winner = breakTie(shapes);
  if (!winner) {
    return {
      kind: CaptureKind.NOTE,
      score: 0,
      evidence: ["empty"],
      alternatives: [],
    };
  }
  return {
    kind: winner.kind,
    score: winner.score,
    evidence: winner.evidence,
    alternatives: shapes.filter((shape) => shape.kind !== winner.kind),
  };
}

export function classifyCapture(text: string): Candidate[] {
  return extractCandidates(text).map((candidate) => {
    const alternatives = shapeScores(candidate.text).filter(
      (shape) =>
        shape.kind !== candidate.classification.kind &&
        shape.kind !== CaptureKind.NOTE,
    );
    return {
      ...candidate,
      classification: { ...candidate.classification, alternatives },
    };
  });
}

export function isAmbiguous(text: string): boolean {
  return (
    shapeScores(text).filter((shape) => shape.kind !== CaptureKind.NOTE)
      .length > 1
  );
}
