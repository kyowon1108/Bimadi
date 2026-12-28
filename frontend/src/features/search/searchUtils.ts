import type { GuidePeriod, SuggestKind } from "@/shared/api/types";
import {
  deadlineStatus,
  dueLabel,
  dueText,
  isBeforeStart,
  isUrgent,
  nowInSeoul,
} from "@/shared/lib/format";

const EXPECTED_MONTH_RE = /^\d{1,2}월/;

export interface SituationDateInfo {
  due: string;
  urgent: boolean;
  date: string;
}

/** 질문 한 줄 아래에 놓을 답. 확인이 필요한 답이면 빈 글자를 돌려준다. */
export function cleanOneLineAnswer(raw?: string | null): string {
  const text = (raw ?? "").replace(/\s+/g, " ").trim();
  if (!text || text.includes("확인 필요") || text.includes("확인이 필요")) return "";
  return text;
}

/** 상황 한 줄에 보일 날짜와 남은 날. 없는 날짜는 지어내지 않는다. */
export function situationDateDisplay(
  item: { when: GuidePeriod | null; big: string },
  now = nowInSeoul(),
): SituationDateInfo {
  const when = item.when;
  if (when && when.ends_at) {
    let startsAt = when.starts_at?.trim() || when.starts_on?.trim() || "";
    let endsAt = when.ends_at.trim();

    if (Array.isArray(when.parts) && when.parts.length > 1) {
      const openPart = when.parts.find(
        (p) => p.ends_at && !deadlineStatus(p.ends_at, now).isClosed,
      );
      if (openPart) {
        startsAt = openPart.starts_at?.trim() || "";
        endsAt = openPart.ends_at.trim();
      }
    }

    const status = deadlineStatus(endsAt, now);
    if (!status.isClosed) {
      const dateStr = dueText(startsAt || null, endsAt, now);
      if (startsAt && isBeforeStart(startsAt, now)) {
        return { due: "", urgent: false, date: dateStr };
      }
      return {
        due: dueLabel(endsAt, now),
        urgent: isUrgent(status.dday, false),
        date: dateStr,
      };
    }
  }

  const big = (item.big ?? "").trim();
  if (EXPECTED_MONTH_RE.test(big)) {
    return { due: "", urgent: false, date: big };
  }
  return { due: "", urgent: false, date: "" };
}

export interface HighlightPart {
  text: string;
  match: boolean;
}

function escapeRegExp(raw: string): string {
  return raw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** 자동 완성 문장에서 입력어와 맞는 부분을 나눠 돌려준다. */
export function splitHighlight(text: string, query: string): HighlightPart[] {
  const trimmed = query.trim();
  if (!text || !trimmed) return [{ text, match: false }];

  const tokens = Array.from(
    new Set(
      trimmed
        .split(/\s+/)
        .map((t) => t.trim())
        .filter(Boolean),
    ),
  ).sort((a, b) => b.length - a.length);

  if (tokens.length === 0) return [{ text, match: false }];

  const re = new RegExp(`(${tokens.map(escapeRegExp).join("|")})`, "gi");
  const rawParts = text.split(re);
  if (rawParts.length <= 1) return [{ text, match: false }];

  const lowerTokens = new Set(tokens.map((t) => t.toLowerCase()));
  const out: HighlightPart[] = [];
  for (const part of rawParts) {
    if (!part) continue;
    out.push({ text: part, match: lowerTokens.has(part.toLowerCase()) });
  }
  return out;
}

export function suggestKindLabel(kind: SuggestKind): string {
  switch (kind) {
    case "department":
      return "학과";
    case "question":
      return "질문";
    case "notice":
      return "공지";
    default:
      return "";
  }
}

/** 한국어 조사 `로` / `으로`를 붙여 `wkdgkrrma로 찾기`, `장학금으로 찾기`처럼 만든다. */
export function withDirectionParticle(term: string): string {
  const trimmed = term.trim();
  if (!trimmed) return "";
  const last = trimmed.charCodeAt(trimmed.length - 1);
  if (last >= 0xac00 && last <= 0xd7a3) {
    const jong = (last - 0xac00) % 28;
    return `${trimmed}${jong === 0 || jong === 8 ? "로" : "으로"}`;
  }
  return `${trimmed}로`;
}
