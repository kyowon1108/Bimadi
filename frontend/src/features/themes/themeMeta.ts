import { mascot, type Still } from "@/features/notices/sources";
import { formatShortDate } from "@/shared/lib/format";
import type { ThemeDateItem, ThemeId, ThemeSummary } from "./themeApi";

/** 가이드 여섯 주제의 고정 순서. 자리가 바뀌지 않게 고정한다. */
export const THEME_ORDER: readonly ThemeId[] = [
  "tuition",
  "enroll",
  "leave",
  "major",
  "grad",
  "earn",
] as const;

/** 나머지 세 주제의 고정 순서. 여섯 주제 뒤에 이어 둔다. */
export const MORE_ORDER: readonly string[] = ["exchange", "campus", "office"] as const;

const THEME_MASCOTS: Record<string, string> = {
  tuition: "money-2",
  enroll: "academic-4",
  leave: "academic-2",
  major: "academic-1",
  grad: "experience-4",
  earn: "career-1",
  exchange: "exchange",
  campus: "library",
  office: "life-2",
};

export function themePhoto(id: string): Still {
  return mascot(THEME_MASCOTS[id] ?? "academic-1");
}

export function orderThemes(items: readonly ThemeSummary[]): ThemeSummary[] {
  const rank = new Map<string, number>(THEME_ORDER.map((id, idx) => [id, idx]));
  return [...items].sort((a, b) => (rank.get(a.id) ?? 99) - (rank.get(b.id) ?? 99));
}

export function orderMoreTopics<T extends { id: string }>(items: readonly T[]): T[] {
  const rank = new Map<string, number>(MORE_ORDER.map((id, idx) => [id, idx]));
  return [...items].sort((a, b) => (rank.get(a.id) ?? 99) - (rank.get(b.id) ?? 99));
}

export function themeHref(id: string): string {
  return `/theme/?id=${encodeURIComponent(id)}`;
}

function isoDay(raw?: string | null): string {
  const trimmed = (raw ?? "").trim().slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(trimmed) ? trimmed : "";
}

/** 짧은 날짜 범위. `2.1` 또는 `2.1 ~ 2.26`. */
export function formatThemeDateCompact(item: ThemeDateItem | null | undefined): string {
  if (!item) return "";
  const start = isoDay(item.starts_on);
  const end = isoDay(item.ends_on);
  if (start && end && start !== end) return `${formatShortDate(start)} ~ ${formatShortDate(end)}`;
  if (start) return formatShortDate(start);
  if (end) return formatShortDate(end);
  return "";
}

export function themeDateScheduleHref(item: ThemeDateItem | null | undefined): string {
  const day = isoDay(item?.starts_on) || isoDay(item?.ends_on);
  return day ? `/schedule/?date=${encodeURIComponent(day)}` : "/schedule/";
}

const SITUATIONS_SHOWN = 3;

/** 카드 아래 상황 이름. 최대 셋까지 잇고, 탭 이름에 쉼표가 있으면 세로줄로 나눈다. */
export function themeSituationNames(theme: ThemeSummary): string {
  const names = (theme.situations ?? [])
    .map((s) => s.tab)
    .filter((tab) => tab !== theme.title)
    .slice(0, SITUATIONS_SHOWN);
  const sep = names.some((name) => name.includes(",")) ? " | " : ", ";
  return names.join(sep);
}
