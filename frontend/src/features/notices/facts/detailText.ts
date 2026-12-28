export type InlineTextSegment =
  | { kind: "text"; value: string }
  | { kind: "link"; label: string; href: string; host: string };

export interface PhoneTextToken {
  kind: "text" | "phone";
  value: string;
}

const RAW_URL_RE =
  /(?:https?:\/\/|(?<![@A-Za-z0-9.-])www\.)[^\s<>\]"'「」『』【】\uAC00-\uD7A3\u3131-\u318E]+/gi;
const TRAILING_PUNCT_RE = /[).,]+$/;
const PHONE_RE = /(\d{2,4}-\d{3,4}-\d{4}(?:~\d+)?|1[568]\d{2}-\d{4})/g;

function normalizeHttpUrl(raw: string): { cleaned: string; href: string; host: string } | null {
  const cleaned = raw.replace(TRAILING_PUNCT_RE, "");
  if (!cleaned) return null;
  const candidate = /^https?:\/\//i.test(cleaned) ? cleaned : `https://${cleaned}`;
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    const host = parsed.hostname.replace(/^www\./i, "");
    if (!host || !host.includes(".") || host.endsWith(".")) return null;
    return { cleaned, href: parsed.href, host };
  } catch {
    return null;
  }
}

function cleanRemainingLabel(beforeRaw: string, afterRaw: string): string {
  let before = beforeRaw;
  let after = afterRaw;

  // 주소를 뺀 자리에 빈 괄호 `()`만 남으면 함께 걷어 낸다
  if (/\(\s*$/.test(before) && /^\s*\)/.test(after)) {
    before = before.replace(/\(\s*$/, "");
    after = after.replace(/^\s*\)/, "");
  }

  before = before.trim();
  after = after.trim();

  if (/^[.,，:：;]+$/.test(after)) {
    after = "";
  }
  if (!after) {
    before = before.replace(/[:：,，]\s*$/, "").trim();
  }
  if (!before) {
    after = after.replace(/^[,，.:：]\s*/, "").trim();
  }

  const sep = before && after ? (/^[,.)]/.test(after) ? "" : " ") : "";
  const joined = `${before}${sep}${after}`.replace(/\s+/g, " ").trim();
  return /[가-힣A-Za-z0-9]/.test(joined) ? joined : "";
}

/**
 * 한 줄의 글에서 http(s)/www 주소를 뽑아 링크 조각으로 바꾼다.
 * 주소가 하나면 주소를 뺀 나머지 말 전체를 링크 이름으로 쓰고, 남은 말이 없으면 도메인을 쓴다.
 */
export function parseInlineText(text: string): InlineTextSegment[] {
  const matches: { start: number; end: number; href: string; host: string }[] = [];

  for (const m of text.matchAll(new RegExp(RAW_URL_RE.source, "gi"))) {
    const start = m.index ?? 0;
    const parsed = normalizeHttpUrl(m[0]);
    if (!parsed) continue;
    matches.push({
      start,
      end: start + parsed.cleaned.length,
      href: parsed.href,
      host: parsed.host,
    });
  }

  if (matches.length === 0) {
    return [{ kind: "text", value: text }];
  }

  if (matches.length === 1) {
    const m = matches[0];
    const remaining = cleanRemainingLabel(text.slice(0, m.start), text.slice(m.end));
    return [
      {
        kind: "link",
        label: remaining || m.host,
        href: m.href,
        host: m.host,
      },
    ];
  }

  const segments: InlineTextSegment[] = [];
  let cursor = 0;
  for (const m of matches) {
    if (m.start > cursor) {
      segments.push({ kind: "text", value: text.slice(cursor, m.start) });
    }
    segments.push({ kind: "link", label: m.host, href: m.href, host: m.host });
    cursor = m.end;
  }
  if (cursor < text.length) {
    segments.push({ kind: "text", value: text.slice(cursor) });
  }
  return segments;
}

/** 전화번호(`02-940-5340`, `02-940-5082~3`, `1644-8778`)가 줄바꿈에서 끊기지 않게 조각낸다. */
export function splitPhoneTokens(text: string): PhoneTextToken[] {
  const parts = text.split(PHONE_RE);
  if (parts.length === 1) return [{ kind: "text", value: text }];

  const tokens: PhoneTextToken[] = [];
  for (let i = 0; i < parts.length; i++) {
    const value = parts[i];
    if (!value) continue;
    tokens.push({ kind: i % 2 === 1 ? "phone" : "text", value });
  }
  return tokens;
}
