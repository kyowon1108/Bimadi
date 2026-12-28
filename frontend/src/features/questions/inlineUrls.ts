import type { RichSegment } from "@/shared/api/types";
import { segmentsText, sliceSegments } from "./answerRich";

type InlineUrlPart =
  | { kind: "segments"; segments: RichSegment[] }
  | { kind: "link"; label: string; host: string; href: string };

export const URL_RE = /https?:\/\/[^\s)\]},"'<>「」『』【】\uAC00-\uD7A3\u3131-\u318E]+/g;
const PAREN_URL_RE = /([가-힣A-Za-z0-9·\-/]+)\((https?:\/\/[^)\s\uAC00-\uD7A3\u3131-\u318E]+)\)/g;

/** URL을 호스트 중심의 짧은 표시 이름으로 줄인다. */
function shortenUrl(rawUrl: string): string {
  try {
    const parsed = new URL(rawUrl);
    const host = parsed.hostname.replace(/^www\./i, "");
    const path = parsed.pathname.replace(/\/+$/, "");
    if (host === "instagram.com" && path.length > 1) {
      return `${host}${path}`;
    }
    return host || rawUrl;
  } catch {
    return rawUrl.replace(/^https?:\/\/(?:www\.)?/i, "").split("/")[0] || rawUrl;
  }
}

/** URL 앞뒤 문장부호를 보존하면서 짧은 링크 조각으로 나눈다. */
export function tokenizeInlineUrls(segments: RichSegment[]): InlineUrlPart[] {
  const text = segmentsText(segments);
  if (!/https?:\/\//i.test(text)) {
    return [{ kind: "segments", segments }];
  }

  // 먼저 `이름(https://...)` 꼴을 찾고, 겹치지 않는 일반 `https://...`을 찾는다.
  const matches: { start: number; end: number; label: string; href: string; host: string }[] = [];

  for (const m of text.matchAll(new RegExp(PAREN_URL_RE.source, "g"))) {
    const start = m.index ?? 0;
    const label = m[1];
    const href = m[2].replace(/[.,;:!?]+$/, "");
    matches.push({
      start,
      end: start + m[0].length,
      label,
      href,
      host: shortenUrl(href),
    });
  }

  for (const m of text.matchAll(new RegExp(URL_RE.source, "g"))) {
    const start = m.index ?? 0;
    const cleaned = m[0].replace(/[.,;:!?]+$/, "");
    const end = start + cleaned.length;
    if (matches.some((existing) => start >= existing.start && start < existing.end)) {
      continue;
    }
    const host = shortenUrl(cleaned);
    matches.push({ start, end, label: host, href: cleaned, host });
  }

  if (matches.length === 0) {
    return [{ kind: "segments", segments }];
  }

  matches.sort((a, b) => a.start - b.start);

  const parts: InlineUrlPart[] = [];
  let cursor = 0;
  for (const m of matches) {
    if (m.start > cursor) {
      const before = sliceSegments(segments, cursor, m.start);
      if (before.length > 0) parts.push({ kind: "segments", segments: before });
    }
    parts.push({ kind: "link", label: m.label, host: m.host, href: m.href });
    cursor = m.end;
  }
  if (cursor < text.length) {
    const after = sliceSegments(segments, cursor);
    if (after.length > 0) parts.push({ kind: "segments", segments: after });
  }
  return parts;
}
