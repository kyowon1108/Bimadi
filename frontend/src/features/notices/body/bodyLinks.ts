import type {
  NoticeBody as NoticeBodyData,
  NoticeBodyBlock,
  NoticeBodyLink,
} from "@/shared/api/types";
import {
  cleanInvisible,
  cleanInvisibleWithMap,
  findBestColonIndex,
  isSafeHttpUrl,
  sliceSpans,
  trimUrlTail,
} from "./bodyTextUtils";
import type { LinkSpan, ResolvedBodyBlock, ResolvedCell } from "./bodyTypes";

const RAW_URL_RE = /https?:\/\/[^\s<>"'`「」『』【】《》〈〉]+/gi;
const URL_LOOKALIKE_RE = /^(?:https?:\/\/|www\.|[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::\d+)?(?:\/|$))/i;

interface SanitizedLink {
  rawText: string;
  cleanText: string;
  url: string;
  block?: number;
  row?: number;
  col?: number;
  nth?: number;
}

interface InternalLinkSpan extends LinkSpan {
  source: "exact" | "raw" | "legacy";
}

interface LegacyLinkEntry {
  link: SanitizedLink;
  used: boolean;
}

function nonNegInt(value: unknown): number | undefined {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : undefined;
}

function sanitizeLinks(links: NoticeBodyLink[] | undefined): SanitizedLink[] {
  if (!Array.isArray(links) || links.length === 0) return [];
  const cleaned: SanitizedLink[] = [];
  for (const item of links) {
    if (!item || typeof item.text !== "string" || typeof item.url !== "string") continue;
    const cleanText = cleanInvisible(item.text);
    const url = cleanInvisible(item.url).trim();
    if (!cleanText.trim() || !isSafeHttpUrl(url)) continue;
    cleaned.push({
      rawText: item.text,
      cleanText,
      url,
      block: nonNegInt(item.block),
      row: nonNegInt(item.row),
      col: nonNegInt(item.col),
      nth: nonNegInt(item.nth),
    });
  }
  return cleaned;
}

function spansOverlap(spans: LinkSpan[], start: number, end: number): boolean {
  return spans.some((s) => start < s.end && end > s.start);
}

function findNthIndex(text: string, needle: string, nth: number): number {
  if (!needle || nth < 0) return -1;
  let at = -1;
  for (let i = 0; i <= nth; i += 1) {
    at = text.indexOf(needle, at + 1);
    if (at === -1) return -1;
  }
  return at;
}

function findLineBounds(text: string, idx: number): { start: number; end: number } {
  const prevNl = text.lastIndexOf("\n", idx - 1);
  const nextNl = text.indexOf("\n", idx);
  return { start: prevNl === -1 ? 0 : prevNl + 1, end: nextNl === -1 ? text.length : nextNl };
}

function resolveUnitSpans(
  rawText: string,
  exactLinks: SanitizedLink[],
  legacyPool: LegacyLinkEntry[],
  blockIdx: number,
  cellPos?: { row: number; col: number },
): { text: string; spans: LinkSpan[] } {
  const { text: cleanedText, rawToClean } = cleanInvisibleWithMap(rawText);
  const spans: InternalLinkSpan[] = [];

  for (const link of exactLinks) {
    const rawStart = findNthIndex(rawText, link.rawText, link.nth!);
    if (rawStart === -1) continue;
    const start = rawToClean[rawStart];
    const end = rawToClean[rawStart + link.rawText.length];
    if (start === undefined || end === undefined || start >= end) continue;
    if (spansOverlap(spans, start, end)) continue;
    const shown = cleanedText.slice(start, end);
    spans.push({ start, end, href: link.url, isUrlText: URL_LOOKALIKE_RE.test(shown.trim()), source: "exact" });
  }

  for (const match of cleanedText.matchAll(RAW_URL_RE)) {
    const start = match.index ?? 0;
    const trimmed = trimUrlTail(match[0]);
    if (!isSafeHttpUrl(trimmed)) continue;
    const end = start + trimmed.length;
    if (!spansOverlap(spans, start, end)) {
      spans.push({ start, end, href: trimmed, isUrlText: true, source: "raw" });
    }
  }

  let legacyCursor = 0;
  for (const entry of legacyPool) {
    if (entry.used) continue;
    const { link } = entry;
    if (link.block !== undefined && link.block !== blockIdx) continue;
    if (cellPos) {
      if (link.row !== undefined && link.row !== cellPos.row) continue;
      if (link.col !== undefined && link.col !== cellPos.col) continue;
    } else if (link.row !== undefined || link.col !== undefined) {
      continue;
    }

    const needle = cleanedText.includes(link.cleanText) ? link.cleanText : link.cleanText.trim();
    if (!needle) continue;

    const candidates: number[] = [];
    let from = 0;
    while (from <= cleanedText.length - needle.length) {
      const idx = cleanedText.indexOf(needle, from);
      if (idx === -1) break;
      candidates.push(idx);
      from = idx + 1;
    }
    if (candidates.length === 0) continue;

    if (/^https?:\/\//i.test(needle)) {
      const ordered = [...candidates.filter((i) => i >= legacyCursor), ...candidates.filter((i) => i < legacyCursor)];
      const replaceable = ordered.find((idx) => {
        const end = idx + needle.length;
        const hits = spans.filter((s) => idx < s.end && end > s.start);
        return hits.length > 0 && hits.every((s) => s.source === "raw");
      });
      if (replaceable !== undefined) {
        const end = replaceable + needle.length;
        for (let i = spans.length - 1; i >= 0; i -= 1) {
          if (replaceable < spans[i].end && end > spans[i].start) spans.splice(i, 1);
        }
        spans.push({ start: replaceable, end, href: link.url, isUrlText: true, source: "legacy" });
        entry.used = true;
        legacyCursor = end;
        continue;
      }
    }

    const available = candidates.filter((idx) => !spansOverlap(spans, idx, idx + needle.length));
    if (available.length === 0) continue;
    const afterCursor = available.filter((idx) => idx >= legacyCursor);
    const pool = afterCursor.length > 0 ? afterCursor : available;
    const isUrlLike = URL_LOOKALIKE_RE.test(needle);
    let chosen = pool[0];

    if (pool.length > 1 && !needle.includes("\n") && !needle.endsWith(":") && !isUrlLike) {
      const nonLabel = pool.filter((idx) => {
        const bounds = findLineBounds(cleanedText, idx);
        const lineText = cleanedText.slice(bounds.start, bounds.end);
        const lineColon = findBestColonIndex(lineText, sliceSpans(spans, bounds.start, bounds.end - bounds.start));
        if (lineColon <= 0) return true;
        const relEnd = idx - bounds.start + needle.length;
        if (relEnd > lineColon) return true;
        if (pool.some((c) => c >= bounds.start + lineColon + 1 && c < bounds.end)) return false;
        const afterChar = cleanedText[idx + needle.length] ?? "";
        if (needle.length <= 10 && /[\s가-힣]/.test(afterChar)) {
          if (lineText.slice(relEnd, lineColon).trim().length > 0) return false;
        }
        return true;
      });
      if (nonLabel.length > 0) chosen = nonLabel[0];
    }

    const end = chosen + needle.length;
    spans.push({ start: chosen, end, href: link.url, isUrlText: isUrlLike, source: "legacy" });
    entry.used = true;
    legacyCursor = end;
  }

  spans.sort((a, b) => a.start - b.start);

  const merged: LinkSpan[] = [];
  for (const span of spans) {
    const prev = merged[merged.length - 1];
    if (
      prev &&
      prev.href === span.href &&
      prev.isUrlText === span.isUrlText &&
      /^[ \t]+$/.test(cleanedText.slice(prev.end, span.start))
    ) {
      prev.end = span.end;
    } else {
      merged.push({ start: span.start, end: span.end, href: span.href, isUrlText: span.isUrlText });
    }
  }
  return { text: cleanedText, spans: merged };
}

/** 구조화 본문의 블록과 표 칸마다 링크 위치를 확정한다. */
export function resolveBodyBlocks(body: NoticeBodyData): ResolvedBodyBlock[] {
  const sanitized = sanitizeLinks(body.links);
  const exactTextLinks = new Map<number, SanitizedLink[]>();
  const exactCellLinks = new Map<string, SanitizedLink[]>();
  const legacyPool: LegacyLinkEntry[] = [];

  for (const link of sanitized) {
    if (link.nth !== undefined && link.block !== undefined) {
      if (link.row !== undefined && link.col !== undefined) {
        const key = `${link.block}:${link.row}:${link.col}`;
        const list = exactCellLinks.get(key) ?? [];
        list.push(link);
        exactCellLinks.set(key, list);
      } else if (link.row === undefined && link.col === undefined) {
        const list = exactTextLinks.get(link.block) ?? [];
        list.push(link);
        exactTextLinks.set(link.block, list);
      } else {
        legacyPool.push({ link, used: false });
      }
    } else {
      legacyPool.push({ link, used: false });
    }
  }

  return body.blocks.map((block: NoticeBodyBlock, blockIdx: number): ResolvedBodyBlock => {
    if ("rows" in block) {
      const resolvedRows = block.rows.map((row, rowIdx) =>
        row.map((cell, colIdx): ResolvedCell => {
          const exact = exactCellLinks.get(`${blockIdx}:${rowIdx}:${colIdx}`) ?? [];
          const { text, spans } = resolveUnitSpans(cell.text, exact, legacyPool, blockIdx, {
            row: rowIdx,
            col: colIdx,
          });
          return { cell, text, spans };
        }),
      );
      return { kind: "table", rows: resolvedRows };
    }

    const exact = exactTextLinks.get(blockIdx) ?? [];
    const { text, spans } = resolveUnitSpans(block.text, exact, legacyPool, blockIdx);
    return { kind: "text", text, spans };
  });
}
