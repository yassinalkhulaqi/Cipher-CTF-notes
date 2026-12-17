import {
  Code2,
  Flag,
  Globe,
  Hash,
  KeyRound,
  Link2,
  StickyNote,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { KIND_LABELS, confidenceOf, type CaptureKind } from "./types";

const KIND_ICONS: Readonly<Record<CaptureKind, LucideIcon>> = {
  url: Link2,
  flag: Flag,
  hash: Hash,
  ip: Globe,
  code: Code2,
  credential: KeyRound,
  note: StickyNote,
};

export interface KindBadgeProps {
  readonly kind: CaptureKind;
  readonly score?: number;
  readonly short?: boolean;
}

export function kindConfidence(score: number): string {
  return `${Math.round(confidenceOf(score) * 100)}%`;
}

export function KindBadge({ kind, score, short = false }: KindBadgeProps) {
  const Icon = KIND_ICONS[kind];
  const label = KIND_LABELS[kind];
  const confidence = score === undefined ? "" : ` (${kindConfidence(score)})`;
  return (
    <span
      className={`ci-badge ci-badge--${kind}`}
      aria-label={`${label} capture${confidence}`}
      title={`${label}${confidence}`}
    >
      <Icon aria-hidden={true} size={14} />
      {short ? null : <span className="ci-badge__label">{label}</span>}
      {score === undefined ? null : (
        <span className="ci-badge__score">{kindConfidence(score)}</span>
      )}
    </span>
  );
}
