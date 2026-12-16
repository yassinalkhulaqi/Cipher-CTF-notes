import {
  type EvidenceKind,
  type SignatureMatch,
  coerceKind,
  isRecord,
  readNumber,
  readString,
} from "./types";
import { printableRatio } from "./strings";

export interface Signature {
  readonly kind: EvidenceKind;
  readonly magic: readonly number[];
  readonly offset: number;
  readonly description: string;
}

function bytesOf(text: string): number[] {
  return [...text].map((char) => char.charCodeAt(0));
}

export const SIGNATURES: readonly Signature[] = [
  {
    kind: "png",
    magic: [0x89, ...bytesOf("PNG\r\n\x1a\n")],
    offset: 0,
    description: "PNG image header",
  },
  {
    kind: "jpeg",
    magic: [0xff, 0xd8, 0xff],
    offset: 0,
    description: "JPEG start of image",
  },
  {
    kind: "pdf",
    magic: bytesOf("%PDF-"),
    offset: 0,
    description: "PDF document header",
  },
  {
    kind: "elf",
    magic: [0x7f, ...bytesOf("ELF")],
    offset: 0,
    description: "ELF executable",
  },
  {
    kind: "zip",
    magic: bytesOf("PK\x03\x04"),
    offset: 0,
    description: "ZIP local file header",
  },
  {
    kind: "zip",
    magic: bytesOf("PK\x05\x06"),
    offset: 0,
    description: "ZIP end of central directory",
  },
  {
    kind: "gzip",
    magic: [0x1f, 0x8b, 0x08],
    offset: 0,
    description: "GZIP stream",
  },
  {
    kind: "sqlite",
    magic: bytesOf("SQLite format 3\u0000"),
    offset: 0,
    description: "SQLite database",
  },
];

export function startsWithBytes(
  bytes: Uint8Array,
  magic: readonly number[],
  offset = 0,
): boolean {
  if (bytes.length < offset + magic.length) return false;
  return magic.every((value, index) => bytes[offset + index] === value);
}

export function indexOfBytes(
  bytes: Uint8Array,
  needle: readonly number[],
): number {
  if (needle.length === 0) return 0;
  const last = bytes.length - needle.length;
  for (let start = 0; start <= last; start += 1) {
    if (needle.every((value, index) => bytes[start + index] === value)) {
      return start;
    }
  }
  return -1;
}

export function hexSignature(magic: readonly number[]): string {
  return magic.map((value) => value.toString(16).padStart(2, "0")).join("");
}

export function matchSignature(bytes: Uint8Array, name = ""): SignatureMatch {
  for (const signature of SIGNATURES) {
    if (startsWithBytes(bytes, signature.magic, signature.offset)) {
      return {
        kind: signature.kind,
        signature: hexSignature(signature.magic),
        offset: signature.offset,
        description: signature.description,
      };
    }
  }
  const mz = bytesOf("MZ");
  if (startsWithBytes(bytes, mz)) {
    const peHeader = bytesOf("PE\u0000\u0000");
    const hasHeader = indexOfBytes(bytes.subarray(0, 1024), peHeader) >= 0;
    return {
      kind: "pe",
      signature: hexSignature(mz),
      offset: 0,
      description: hasHeader ? "PE executable" : "DOS MZ stub",
    };
  }
  if (bytes.length > 0 && printableRatio(bytes) >= 0.85) {
    return {
      kind: "text",
      signature: "text",
      offset: 0,
      description: `Printable text (${Math.round(printableRatio(bytes) * 100)}% ASCII)`,
    };
  }
  return {
    kind: "unknown",
    signature: "unknown",
    offset: 0,
    description: name ? `No known signature (${name})` : "No known signature",
  };
}

export function sniffKind(bytes: Uint8Array, name = ""): EvidenceKind {
  return matchSignature(bytes, name).kind;
}

export function signatureFromJson(raw: unknown): SignatureMatch {
  if (!isRecord(raw)) {
    return {
      kind: "unknown",
      signature: "unknown",
      offset: 0,
      description: "",
    };
  }
  return {
    kind: coerceKind(readString(raw.kind)),
    signature: readString(raw.signature, "unknown"),
    offset: Math.max(0, readNumber(raw.offset)),
    description: readString(raw.description),
  };
}
