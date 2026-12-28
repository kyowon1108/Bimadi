import type {
  NoticeBody as NoticeBodyData,
  NoticeBodyBlock,
  NoticeBodyCell,
} from "@/shared/api/types";
import { HANGUL_LIST_CHARS, HANGUL_PAREN, isNumericListMarker, parseNoticeBody } from "./bodyLegacy";
import { cleanInvisible, findBestColonIndex, sliceSpans, splitLinesWithOffsets } from "./bodyTextUtils";
import { DIVIDER_LINE_RE, type LinkSpan, type ParsedLine, type SpannedText } from "./bodyTypes";

const SHORT_BODY_CHAR_LIMIT = 400;
const PROSE_ENDING_RE =
  /(?:합니다|됩니다|바랍니다|있습니다|드립니다|없습니다|않습니다|가능합니다|입니다|세요|해요|끝|!!|!\*?)\.?$/;
const ATTACHMENT_HEADER_RE = /^붙임\s*\d*[.)]/;
const TOP_MARKER_RE = /^(\d{1,2}\.|[IVX]{1,4}\.|[□■▶▷●◆])\s*(.+)$/;
const ALPHA_MARKER_RE = new RegExp(`^([${HANGUL_LIST_CHARS}]\\.)\\s+(.+)$`);
const SUB_NUM_MARKER_RE = new RegExp(
  `^(\\d{1,2}\\)|[⑴-⒂]|\\(\\d{1,2}\\)|[${HANGUL_LIST_CHARS}]\\)|${HANGUL_PAREN})\\s*(.+)$`,
);
const CIRCLED_MARKER_RE = /^([①-⑳])\s*(.+)$/;
const BULLET_CHAR_RE = /^([-•·○◇▪▫★*]|🔗)\s*(.+)$/u;
const NOTE_RE = /^(※)\s*(.+)$/;
const STANDALONE_URL_RE = /^https?:\/\/\S+$/i;

function isValidCell(cell: unknown): cell is NoticeBodyCell {
  return Boolean(cell && typeof cell === "object" && typeof (cell as NoticeBodyCell).text === "string");
}

function isValidBlock(block: unknown): block is NoticeBodyBlock {
  if (!block || typeof block !== "object") return false;
  if ("rows" in block) {
    const rows = (block as { rows: unknown }).rows;
    return Array.isArray(rows) && rows.every((row) => Array.isArray(row) && row.every(isValidCell));
  }
  if ("text" in block) {
    return typeof (block as { text: unknown }).text === "string";
  }
  return false;
}

export function hasVisibleLines(rawText: string): boolean {
  return cleanInvisible(rawText)
    .split(/\r?\n/)
    .some((line) => {
      const trimmed = line.trim();
      return trimmed.length > 0 && !DIVIDER_LINE_RE.test(trimmed) && !/^[□▫]$/.test(trimmed);
    });
}

function tableHasVisibleContent(rows: NoticeBodyCell[][]): boolean {
  return rows.some((row) => row.some((cell) => hasVisibleLines(cell.text)));
}

export function isUsableStructuredBody(body: NoticeBodyData | null | undefined): body is NoticeBodyData {
  if (!body || typeof body !== "object" || !Array.isArray(body.blocks) || body.blocks.length === 0) {
    return false;
  }
  if (!body.blocks.every(isValidBlock)) return false;
  return body.blocks.some((block) =>
    "rows" in block ? tableHasVisibleContent(block.rows) : hasVisibleLines(block.text),
  );
}

export function hasNoticeBody(body: NoticeBodyData | null | undefined, bodyText?: string): boolean {
  if (isUsableStructuredBody(body)) return true;
  return Boolean(typeof bodyText === "string" && parseNoticeBody(bodyText).length > 0);
}

export function isShortNoticeBody(body: NoticeBodyData | null | undefined, bodyText?: string): boolean {
  if (isUsableStructuredBody(body)) {
    let totalChars = 0;
    for (const block of body.blocks) {
      if ("rows" in block && tableHasVisibleContent(block.rows)) return false;
      if ("text" in block) {
        totalChars += cleanInvisible(block.text).trim().length;
        if (totalChars > SHORT_BODY_CHAR_LIMIT) return false;
      }
    }
    return true;
  }
  return cleanInvisible(bodyText ?? "").trim().length <= SHORT_BODY_CHAR_LIMIT;
}

function isShortHeadingCandidate(text: string, maxLen: number): boolean {
  const trimmed = text.trim();
  if (!trimmed || trimmed.length > maxLen) return false;
  return !PROSE_ENDING_RE.test(trimmed) && !/[.,]$/.test(trimmed) && !/https?:\/\//i.test(trimmed);
}

function matchesBullet(line: string): RegExpMatchArray | null {
  const m = line.match(BULLET_CHAR_RE);
  if (!m) return null;
  if (m[1] === "-" && !/^-\s+/.test(line) && !/^[가-힣A-Za-z[(「『<]/.test(m[2])) return null;
  return m;
}

function isNextLineListLike(nextLine: string | undefined): boolean {
  if (!nextLine) return false;
  return Boolean(
    matchesBullet(nextLine) ||
      SUB_NUM_MARKER_RE.test(nextLine) ||
      CIRCLED_MARKER_RE.test(nextLine) ||
      NOTE_RE.test(nextLine),
  );
}

function tailSpans(line: SpannedText, rest: string): LinkSpan[] {
  return sliceSpans(line.spans, line.text.length - rest.length, rest.length);
}

export function parseStructuredLines(
  cleanedText: string,
  blockSpans: LinkSpan[],
  totalBlockCount: number,
  compactMode = false,
): ParsedLine[] {
  const rawLines = splitLinesWithOffsets(cleanedText, blockSpans);
  if (rawLines.length === 0) return [];

  if (!compactMode && ATTACHMENT_HEADER_RE.test(rawLines[0].text)) {
    return rawLines.map((line, i) => {
      if (i === 0) {
        const m = line.text.match(/^(붙임)\s+(.+)$/);
        if (m) {
          return { kind: "item", marker: m[1], text: m[2], spans: tailSpans(line, m[2]), continuations: [], level: 0, strongPrefix: true };
        }
      }
      const num = line.text.match(/^(\d{1,2}\.)\s+(.+)$/);
      if (num && isNumericListMarker(line.text, num[1], num[2])) {
        return { kind: "item", marker: num[1], text: num[2], spans: tailSpans(line, num[2]), continuations: [], level: 1 };
      }
      return { kind: "paragraph", text: line.text, spans: line.spans };
    });
  }

  const items: ParsedLine[] = [];
  let sawBoxHeading = false;
  let sawSubParent = false;

  for (let i = 0; i < rawLines.length; i += 1) {
    const lineObj = rawLines[i];
    const line = lineObj.text;
    const nextLine = rawLines[i + 1]?.text;

    if (
      !compactMode &&
      lineObj.spans.length === 1 &&
      lineObj.spans[0].start === 0 &&
      lineObj.spans[0].end === line.length &&
      lineObj.spans[0].isUrlText &&
      STANDALONE_URL_RE.test(line)
    ) {
      items.push({ kind: "url", text: line, href: lineObj.spans[0].href });
      continue;
    }

    const noteMatch = line.match(NOTE_RE);
    if (noteMatch) {
      items.push({ kind: "note", marker: noteMatch[1], text: noteMatch[2], spans: tailSpans(lineObj, noteMatch[2]), continuations: [], indent: sawSubParent && !compactMode });
      continue;
    }

    const topMatch = line.match(TOP_MARKER_RE);
    if (topMatch && isNumericListMarker(line, topMatch[1], topMatch[2])) {
      const [, marker, rest] = topMatch;
      const restSpans = tailSpans(lineObj, rest);
      const hasKv = findBestColonIndex(rest, restSpans) > 0;
      if (marker === "□" || marker === "■") sawBoxHeading = true;
      if (!compactMode && !hasKv && isShortHeadingCandidate(rest, 42)) {
        sawSubParent = false;
        items.push({ kind: "heading", marker, text: rest, spans: restSpans, level: 0 });
      } else {
        const isNested = (marker === "◆" || marker === "●") && sawSubParent && !compactMode;
        items.push({ kind: "item", marker, text: rest, spans: restSpans, continuations: [], level: isNested ? 2 : 0, strongPrefix: hasKv && !isNested });
      }
      continue;
    }

    const alphaMatch = line.match(ALPHA_MARKER_RE);
    if (alphaMatch) {
      const [, marker, rest] = alphaMatch;
      const restSpans = tailSpans(lineObj, rest);
      const hasKv = findBestColonIndex(rest, restSpans) > 0;
      if (!compactMode && !hasKv && isShortHeadingCandidate(rest, 42)) {
        sawSubParent = false;
        items.push({ kind: "heading", marker, text: rest, spans: restSpans, level: 0 });
      } else {
        sawSubParent = true;
        items.push({ kind: "item", marker, text: rest, spans: restSpans, continuations: [], level: sawBoxHeading && !compactMode ? 1 : 0, strongPrefix: hasKv });
      }
      continue;
    }

    const subMatch = line.match(SUB_NUM_MARKER_RE);
    if (subMatch) {
      const [, marker, rest] = subMatch;
      const restSpans = tailSpans(lineObj, rest);
      const hasKv = findBestColonIndex(rest, restSpans) > 0;
      const isSubHeading = !compactMode && !hasKv && isShortHeadingCandidate(rest, 38) && (rawLines.length === 1 || isNextLineListLike(nextLine));
      sawSubParent = true;
      items.push(
        isSubHeading
          ? { kind: "heading", marker, text: rest, spans: restSpans, level: 1 }
          : { kind: "item", marker, text: rest, spans: restSpans, continuations: [], level: compactMode ? 0 : 1 },
      );
      continue;
    }

    const circledMatch = line.match(CIRCLED_MARKER_RE);
    if (circledMatch) {
      items.push({ kind: "item", marker: circledMatch[1], text: circledMatch[2], spans: tailSpans(lineObj, circledMatch[2]), continuations: [], level: compactMode ? 0 : sawSubParent ? 2 : 1 });
      continue;
    }

    const bulletMatch = matchesBullet(line);
    if (bulletMatch) {
      const [, marker, rest] = bulletMatch;
      const level: 0 | 1 | 2 = compactMode ? 0 : marker === "★" && items.length === 0 ? 0 : sawSubParent ? 2 : 1;
      items.push({ kind: "item", marker, text: rest, spans: tailSpans(lineObj, rest), continuations: [], level });
      continue;
    }

    const hasKv = findBestColonIndex(line, lineObj.spans) > 0;
    if (!compactMode && !hasKv && i === 0) {
      const isAngleTitle = /^<[^<>]{4,36}>$/.test(line) && !PROSE_ENDING_RE.test(line.slice(1, -1));
      const isLeadHeading =
        rawLines.length > 1 &&
        (isNextLineListLike(nextLine)
          ? isShortHeadingCandidate(line, 32)
          : isShortHeadingCandidate(line, 16) && !/[?!]$/.test(line));
      const isSingleLineTitle = rawLines.length === 1 && totalBlockCount > 1 && isShortHeadingCandidate(line, 48);
      if (isAngleTitle || isLeadHeading || isSingleLineTitle) {
        sawSubParent = false;
        items.push({ kind: "heading", text: line, spans: lineObj.spans, level: 0 });
        continue;
      }
    }

    const prev = items[items.length - 1];
    if (!hasKv && prev && (prev.kind === "item" || prev.kind === "note")) {
      prev.continuations.push(lineObj);
      continue;
    }

    items.push({ kind: "paragraph", text: line, spans: lineObj.spans });
  }

  return items;
}
