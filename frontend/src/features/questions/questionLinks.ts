import type { QuestionEvent } from "@/shared/api/types";
import { formatSpan } from "@/shared/lib/format";

export function questionHref(id: string): string {
  return `/ask/view/?id=${encodeURIComponent(id)}`;
}

export function isHttpUrl(raw: string): boolean {
  return /^https?:\/\//i.test(raw.trim());
}

export function sanitizeTel(raw: string): string {
  return raw.replace(/[^0-9+]/g, "");
}

/** 학사일정 이름과 기간. 예: `복학 신청`, `2.1 ~ 2.26 (금)` */
export function questionEventParts(event: QuestionEvent | undefined): string[] {
  if (!event) return [];
  const title = event.title?.trim() ?? "";
  const hasStart = Boolean(event.start?.trim());
  const hasEnd = Boolean(event.end?.trim());
  const span =
    hasStart && hasEnd
      ? formatSpan(event.start, event.end)
      : hasStart
        ? formatSpan(event.start, event.start)
        : hasEnd
          ? formatSpan(event.end, event.end)
          : "";
  return [title, span].filter(Boolean);
}
