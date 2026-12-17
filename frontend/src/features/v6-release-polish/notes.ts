import {
  MAX_ENTRIES,
  MAX_LINKS,
  MAX_TITLE_LENGTH,
  RELEASE_SECTIONS,
  ReleaseSection,
  VERSION_PATTERN,
  isSemanticVersion,
  parseMember,
  requireText,
  sectionHeading,
  sectionPosition,
  type ValidationIssue,
  validationIssue,
} from "./types";

export const MAX_SUMMARY_LENGTH = 280;
export const MAX_URL_LENGTH = 500;

export interface ReleaseLink {
  label: string;
  url: string;
}

export interface ReleaseEntry {
  summary: string;
  links: readonly ReleaseLink[];
  ticket: string;
  breaking: boolean;
}

export interface SectionNotes {
  section: ReleaseSection;
  entries: readonly ReleaseEntry[];
}

export interface ReleaseNotes {
  version: string;
  title: string;
  summary: string;
  sections: readonly SectionNotes[];
}

export function isTicket(value: string): boolean {
  if (!/^[A-Z][A-Z0-9]*-\d+$/.test(value)) return false;
  const [prefix] = value.split("-");
  return prefix.length > 0;
}

export function makeReleaseLink(input: {
  label: string;
  url: string;
}): ReleaseLink {
  const label = requireText(input.label, "link label", MAX_TITLE_LENGTH);
  const url = requireText(input.url, "link url", MAX_URL_LENGTH);
  if (!url.startsWith("https://") || url.length <= "https://".length) {
    throw new Error(`Release links must be absolute https URLs: ${url}`);
  }
  if (/\s/.test(url))
    throw new Error("Release link URLs cannot contain whitespace");
  return { label, url };
}

export function linkHost(link: ReleaseLink): string {
  return link.url.replace(/^https:\/\//, "").split("/")[0] ?? "";
}

export function makeReleaseEntry(input: {
  summary: string;
  links?: readonly ReleaseLink[];
  ticket?: string;
  breaking?: boolean;
}): ReleaseEntry {
  const links = [...(input.links ?? [])];
  if (links.length > MAX_LINKS) {
    throw new Error(`An entry supports at most ${MAX_LINKS} links`);
  }
  if (new Set(links.map((link) => link.url)).size !== links.length) {
    throw new Error("Entry links must be unique by URL");
  }
  let ticket = "";
  if (input.ticket !== undefined && input.ticket.length > 0) {
    ticket = requireText(input.ticket, "entry ticket", 32).toUpperCase();
    if (!isTicket(ticket)) {
      throw new Error(
        `Invalid ticket reference (expected PROJECT-123): ${ticket}`,
      );
    }
  }
  return {
    summary: requireText(input.summary, "entry summary", MAX_SUMMARY_LENGTH),
    links,
    ticket,
    breaking: input.breaking ?? false,
  };
}

export function renderEntryLine(entry: ReleaseEntry): string {
  const prefix = entry.breaking ? "- **Breaking:** " : "- ";
  const parts = [`${prefix}${entry.summary}`];
  if (entry.ticket) parts.push(` (${entry.ticket})`);
  for (const link of entry.links) parts.push(` [${link.label}](${link.url})`);
  return parts.join("");
}

export function makeSectionNotes(input: {
  section: ReleaseSection | string;
  entries: readonly ReleaseEntry[];
}): SectionNotes {
  if (input.entries.length === 0) {
    throw new Error("A release section needs at least one entry");
  }
  if (input.entries.length > MAX_ENTRIES) {
    throw new Error(`A section supports at most ${MAX_ENTRIES} entries`);
  }
  return {
    section: parseMember(RELEASE_SECTIONS, input.section, "release section"),
    entries: [...input.entries],
  };
}

export function makeReleaseNotes(input: {
  version: string;
  sections: readonly SectionNotes[];
  title?: string;
  summary?: string;
}): ReleaseNotes {
  const version = requireText(input.version, "release version", 32);
  if (!isSemanticVersion(version)) {
    throw new Error(`Invalid semantic version: ${version}`);
  }
  if (input.sections.length === 0) {
    throw new Error("Release notes need at least one section");
  }
  const kinds = input.sections.map((section) => section.section);
  if (new Set(kinds).size !== kinds.length) {
    throw new Error("Release sections must be unique");
  }
  const total = input.sections.reduce(
    (count, section) => count + section.entries.length,
    0,
  );
  if (total > MAX_ENTRIES) {
    throw new Error(`Release notes support at most ${MAX_ENTRIES} entries`);
  }
  const sections = [...input.sections].sort(
    (left, right) =>
      sectionPosition(left.section) - sectionPosition(right.section),
  );
  return {
    version,
    title: requireText(
      input.title ?? `Release ${version}`,
      "release title",
      MAX_TITLE_LENGTH,
    ),
    summary:
      input.summary === undefined || input.summary.length === 0
        ? ""
        : requireText(input.summary, "release summary", MAX_SUMMARY_LENGTH * 2),
    sections,
  };
}

export function notesFromWire(raw: Record<string, unknown>): ReleaseNotes {
  const sections = raw.sections;
  if (!Array.isArray(sections))
    throw new Error("Release sections must be a sequence");
  return makeReleaseNotes({
    version: String(raw.version ?? ""),
    title: String(raw.title ?? ""),
    summary: String(raw.summary ?? ""),
    sections: sections
      .filter(
        (section): section is Record<string, unknown> =>
          typeof section === "object" && section !== null,
      )
      .map((section) => {
        const entries = Array.isArray(section.entries) ? section.entries : [];
        return makeSectionNotes({
          section: String(section.section ?? ""),
          entries: entries
            .filter(
              (entry): entry is Record<string, unknown> =>
                typeof entry === "object" && entry !== null,
            )
            .map((entry) => {
              const links = Array.isArray(entry.links) ? entry.links : [];
              return makeReleaseEntry({
                summary: String(entry.summary ?? ""),
                ticket: String(entry.ticket ?? ""),
                breaking: Boolean(entry.breaking ?? false),
                links: links
                  .filter(
                    (link): link is Record<string, unknown> =>
                      typeof link === "object" && link !== null,
                  )
                  .map((link) =>
                    makeReleaseLink({
                      label: String(link.label ?? ""),
                      url: String(link.url ?? ""),
                    }),
                  ),
              });
            }),
        });
      }),
  });
}

export function notesToWire(notes: ReleaseNotes): Record<string, unknown> {
  return {
    version: notes.version,
    title: notes.title,
    summary: notes.summary,
    sections: notes.sections.map((section) => ({
      section: section.section,
      entries: section.entries.map((entry) => ({
        summary: entry.summary,
        ticket: entry.ticket,
        breaking: entry.breaking,
        links: entry.links.map((link) => ({
          label: link.label,
          url: link.url,
        })),
      })),
    })),
  };
}

export function entryCount(notes: ReleaseNotes): number {
  return notes.sections.reduce(
    (count, section) => count + section.entries.length,
    0,
  );
}

export function breakingCount(notes: ReleaseNotes): number {
  return notes.sections.reduce(
    (count, section) =>
      count + section.entries.filter((entry) => entry.breaking).length,
    0,
  );
}

export function sectionOf(
  notes: ReleaseNotes,
  section: ReleaseSection | string,
): SectionNotes | null {
  const resolved = parseMember(RELEASE_SECTIONS, section, "release section");
  return notes.sections.find((item) => item.section === resolved) ?? null;
}

export function entriesOf(
  notes: ReleaseNotes,
  section: ReleaseSection | string,
): ReleaseEntry[] {
  return sectionOf(notes, section)?.entries.slice() ?? [];
}

export function noteCounts(notes: ReleaseNotes): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const section of notes.sections)
    counts[section.section] = section.entries.length;
  return counts;
}

export function allLinks(notes: ReleaseNotes): ReleaseLink[] {
  const seen = new Map<string, ReleaseLink>();
  for (const section of notes.sections) {
    for (const entry of section.entries) {
      for (const link of entry.links) {
        if (!seen.has(link.url)) seen.set(link.url, link);
      }
    }
  }
  return [...seen.values()];
}

export function allTickets(notes: ReleaseNotes): string[] {
  const seen = new Set<string>();
  for (const section of notes.sections) {
    for (const entry of section.entries) {
      if (entry.ticket) seen.add(entry.ticket);
    }
  }
  return [...seen];
}

export function renderMarkdown(notes: ReleaseNotes): string {
  const lines: string[] = [`# ${notes.title}`, ""];
  if (notes.summary) lines.push(notes.summary, "");
  lines.push(`## ${notes.version}`, "");
  for (const section of notes.sections) {
    lines.push(`### ${sectionHeading(section.section)}`, "");
    for (const entry of section.entries) lines.push(renderEntryLine(entry));
    lines.push("");
  }
  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}

export function validateNotes(notes: ReleaseNotes): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const seen = new Map<string, number>();
  for (const section of notes.sections) {
    for (const entry of section.entries) {
      const key = entry.summary.toLowerCase();
      seen.set(key, (seen.get(key) ?? 0) + 1);
    }
  }
  for (const [summary, count] of [...seen.entries()].sort(([left], [right]) =>
    left.localeCompare(right),
  )) {
    if (count > 1) {
      issues.push(
        validationIssue(
          "release.notes.duplicate_entry",
          `Entry summary is repeated ${count} times`,
          `entries.${summary}`,
        ),
      );
    }
  }
  if (sectionOf(notes, ReleaseSection.ADDED) === null) {
    issues.push(
      validationIssue(
        "release.notes.missing_added",
        "Release notes should describe at least one addition",
        "sections",
      ),
    );
  }
  for (const link of allLinks(notes)) {
    if (!link.url.startsWith("https://")) {
      issues.push(
        validationIssue(
          "release.notes.insecure_link",
          `Link is not secure: ${link.url}`,
          `links.${link.label}`,
        ),
      );
    }
  }
  return issues;
}

export function parseVersion(value: string): [number, number, number, string] {
  const match = VERSION_PATTERN.exec(value.trim());
  if (match === null) throw new Error(`Invalid semantic version: ${value}`);
  return [Number(match[1]), Number(match[2]), Number(match[3]), match[4] ?? ""];
}

export function compareVersions(left: string, right: string): number {
  const lhs = parseVersion(left);
  const rhs = parseVersion(right);
  for (let index = 0; index < 3; index += 1) {
    if (lhs[index] !== rhs[index]) return lhs[index] < rhs[index] ? -1 : 1;
  }
  const leftPre = lhs[3];
  const rightPre = rhs[3];
  if (leftPre === rightPre) return 0;
  if (!leftPre) return 1;
  if (!rightPre) return -1;
  return leftPre < rightPre ? -1 : 1;
}

export function sortReleases(
  releases: readonly ReleaseNotes[],
  newestFirst = true,
): ReleaseNotes[] {
  return [...releases].sort((left, right) =>
    newestFirst
      ? compareVersions(right.version, left.version)
      : compareVersions(left.version, right.version),
  );
}

export function groupEntriesByTicket(
  notes: ReleaseNotes,
): Record<string, ReleaseEntry[]> {
  const groups: Record<string, ReleaseEntry[]> = {};
  for (const section of notes.sections) {
    for (const entry of section.entries) {
      groups[entry.ticket] = [...(groups[entry.ticket] ?? []), entry];
    }
  }
  return Object.fromEntries(
    Object.entries(groups).sort(([left], [right]) => left.localeCompare(right)),
  );
}

export const DEFAULT_NOTES: ReleaseNotes = makeReleaseNotes({
  version: "6.0.0",
  title: "RedScribe 6.0",
  summary: "The v6 platform: one local-first notebook for every engagement.",
  sections: [
    makeSectionNotes({
      section: ReleaseSection.ADDED,
      entries: [
        makeReleaseEntry({
          summary: "Release polish layer with error catalog and budgets",
          ticket: "RS-601",
        }),
        makeReleaseEntry({
          summary: "Onboarding tours, empty states and skeleton previews",
          ticket: "RS-602",
        }),
        makeReleaseEntry({
          summary: "Feature flags with deterministic rollout buckets",
          ticket: "RS-603",
        }),
      ],
    }),
    makeSectionNotes({
      section: ReleaseSection.CHANGED,
      entries: [
        makeReleaseEntry({
          summary: "API envelopes now carry a stable request id",
          ticket: "RS-610",
        }),
      ],
    }),
    makeSectionNotes({
      section: ReleaseSection.FIXED,
      entries: [
        makeReleaseEntry({
          summary: "Skeletons no longer collapse on narrow viewports",
          ticket: "RS-620",
        }),
      ],
    }),
    makeSectionNotes({
      section: ReleaseSection.SECURITY,
      entries: [
        makeReleaseEntry({
          summary: "Release links are restricted to https",
          ticket: "RS-630",
        }),
      ],
    }),
  ],
});

export function sectionTitles(notes: ReleaseNotes): string[] {
  return notes.sections.map((section) => sectionHeading(section.section));
}

export function formatCounts(notes: ReleaseNotes): string {
  return Object.entries(noteCounts(notes))
    .map(([name, count]) => `${name}: ${count}`)
    .join(", ");
}
