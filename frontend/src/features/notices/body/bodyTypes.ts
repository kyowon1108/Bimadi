import type { NoticeBodyCell } from "@/shared/api/types";

export const ZERO_WIDTH_AND_PUA_RE = /[\u200b\u200c\u2060\ufeff\ue000-\uf8ff\ufffd]/g;
export const ZERO_WIDTH_AND_PUA_CHAR_RE = /^[\u200b\u200c\u2060\ufeff\ue000-\uf8ff\ufffd]$/;
export const DIVIDER_LINE_RE = /^[-=_─━*~·•]{3,}$/;

export type LegacyBodyBlock =
  | { kind: "heading"; marker: string; text: string }
  | { kind: "bullets"; items: { marker: string; text: string }[] }
  | { kind: "note"; marker: string; text: string }
  | { kind: "paragraph"; text: string };

export interface LinkSpan {
  start: number;
  end: number;
  href: string;
  isUrlText: boolean;
}

export interface SpannedText {
  text: string;
  spans: LinkSpan[];
}

export type ParsedLine =
  | { kind: "heading"; marker?: string; text: string; spans: LinkSpan[]; level: 0 | 1 }
  | {
      kind: "item";
      marker: string;
      text: string;
      spans: LinkSpan[];
      continuations: SpannedText[];
      level: 0 | 1 | 2;
      strongPrefix?: boolean;
    }
  | {
      kind: "note";
      marker: string;
      text: string;
      spans: LinkSpan[];
      continuations: SpannedText[];
      indent: boolean;
    }
  | { kind: "url"; text: string; href: string }
  | { kind: "paragraph"; text: string; spans: LinkSpan[] };

export interface ResolvedCell {
  cell: NoticeBodyCell;
  text: string;
  spans: LinkSpan[];
}

export interface KvRow {
  parentCell: ResolvedCell | null;
  parentKey: string | null;
  labelCells: ResolvedCell[];
  valueCell: ResolvedCell;
}

export interface KvGroup {
  parentCell: ResolvedCell | null;
  parentKey: string | null;
  entries: { labelCells: ResolvedCell[]; valueCell: ResolvedCell }[];
}

export interface StackedField {
  header: string;
  cells: ResolvedCell[];
  fullRow?: boolean;
}

export interface StackedRow {
  fields: StackedField[];
}

export interface AnalyzedTable {
  totalCols: number;
  kind: "kv" | "grid";
  bannerRow: ResolvedCell[] | null;
  kvRows: KvRow[];
  headRowCount: number;
  stackedRows: StackedRow[];
}

export type ResolvedBodyBlock =
  | { kind: "text"; text: string; spans: LinkSpan[] }
  | { kind: "table"; rows: ResolvedCell[][] };
