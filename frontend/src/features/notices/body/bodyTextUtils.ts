import {
  DIVIDER_LINE_RE,
  type LinkSpan,
  type SpannedText,
  ZERO_WIDTH_AND_PUA_CHAR_RE,
  ZERO_WIDTH_AND_PUA_RE,
} from "./bodyTypes";

const KOREAN_PARTICLE_TAIL_RE =
  /(?:에서는|으로는|에서도|으로도|까지는|부터는|에서|으로|까지|부터|에게|한테|보다|처럼|만큼|이나|라도|마저|조차|은|는|이|가|을|를|의|에|로|와|과|도|만)$/;
const TRAILING_PUNCT_RE = /[.,;:!?~'"`”’]+$/;

export function cleanInvisible(text: string): string {
  if (typeof text !== "string") return "";
  return text.replace(ZERO_WIDTH_AND_PUA_RE, "");
}

export function cleanInvisibleWithMap(raw: string): { text: string; rawToClean: number[] } {
  let out = "";
  const rawToClean = new Array<number>(raw.length + 1);
  for (let i = 0; i < raw.length; i += 1) {
    rawToClean[i] = out.length;
    const ch = raw[i];
    if (!ZERO_WIDTH_AND_PUA_CHAR_RE.test(ch)) out += ch;
  }
  rawToClean[raw.length] = out.length;
  return { text: out, rawToClean };
}

export function isSafeHttpUrl(url: string): boolean {
  const trimmed = url.trim();
  if (!/^https?:\/\//i.test(trimmed)) return false;
  const afterScheme = trimmed.replace(/^https?:\/\//i, "");
  const authority = afterScheme.split(/[/?#\\]/, 1)[0] ?? "";
  if (!authority || authority.includes("@")) return false;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
    return Boolean(parsed.hostname) && !parsed.username && !parsed.password;
  } catch {
    return false;
  }
}

function countChar(str: string, ch: string): number {
  let n = 0;
  for (let i = 0; i < str.length; i += 1) {
    if (str[i] === ch) n += 1;
  }
  return n;
}

/** 본문 안에 적힌 http(s) 주소 끝에서 괄호, 쉼표, 마침표, 한글 조사를 떼어 낸다. */
export function trimUrlTail(raw: string): string {
  let url = raw;
  let prev = "";
  while (url !== prev) {
    prev = url;
    const hangulTail = url.match(/([가-힣]+)$/);
    if (hangulTail) {
      const before = url.slice(0, url.length - hangulTail[1].length);
      url = !/[가-힣]/.test(before) ? before : url.replace(KOREAN_PARTICLE_TAIL_RE, "");
    }
    url = url.replace(TRAILING_PUNCT_RE, "");
    const pairs: [string, string][] = [["(", ")"], ["[", "]"], ["{", "}"]];
    for (const [open, close] of pairs) {
      while (url.endsWith(close) && countChar(url, close) > countChar(url, open)) {
        url = url.slice(0, -1);
      }
    }
  }
  return url;
}

export function sliceSpans(spans: LinkSpan[], offset: number, length: number): LinkSpan[] {
  if (spans.length === 0 || length <= 0) return [];
  const rangeEnd = offset + length;
  const out: LinkSpan[] = [];
  for (const span of spans) {
    const s = Math.max(span.start, offset);
    const e = Math.min(span.end, rangeEnd);
    if (s < e) {
      out.push({ start: s - offset, end: e - offset, href: span.href, isUrlText: span.isUrlText });
    }
  }
  return out;
}

export function findBestColonIndex(text: string, blockedSpans: LinkSpan[]): number {
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] !== ":") continue;
    if (text.slice(i, i + 3) === "://") continue;
    if (i > 0 && /\d/.test(text[i - 1]) && /\d/.test(text[i + 1] ?? "")) continue;
    if (blockedSpans.some((s) => s.start <= i && i < s.end)) continue;

    const rawLabel = text.slice(0, i);
    const label = rawLabel.trim();
    const rest = text.slice(i + 1).trim();
    if (!label || !rest) continue;
    if (label.length > 26 || /[?!]/.test(label)) return -1;
    if (/(?:합니다|됩니다|바랍니다|있습니다|드립니다|없습니다|않습니다|입니다|세요|해요)\.?$/.test(label)) {
      return -1;
    }
    if (countChar(rawLabel, "(") > countChar(rawLabel, ")")) return -1;
    if (countChar(rawLabel, "[") > countChar(rawLabel, "]")) return -1;
    return i;
  }
  return -1;
}

export function splitLinesWithOffsets(text: string, spans: LinkSpan[]): SpannedText[] {
  const lines: SpannedText[] = [];
  let cursor = 0;

  while (cursor <= text.length) {
    let end = text.indexOf("\n", cursor);
    let nextCursor: number;
    if (end === -1) {
      end = text.length;
      nextCursor = text.length + 1;
    } else {
      nextCursor = end + 1;
      if (end > cursor && text[end - 1] === "\r") end -= 1;
    }

    let trimStart = cursor;
    let trimEnd = end;
    while (trimStart < trimEnd && /\s/.test(text[trimStart])) trimStart += 1;
    while (trimEnd > trimStart && /\s/.test(text[trimEnd - 1])) trimEnd -= 1;

    const lineText = text.slice(trimStart, trimEnd);
    if (lineText.length > 0 && !DIVIDER_LINE_RE.test(lineText) && !/^[□▫]$/.test(lineText)) {
      lines.push({ text: lineText, spans: sliceSpans(spans, trimStart, trimEnd - trimStart) });
    }
    cursor = nextCursor;
  }

  return lines;
}
