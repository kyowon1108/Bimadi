import type { DailyMenu, MealCorner, MealRow, MealsResponse } from "@/shared/api/types";
import { formatShortDate } from "@/shared/lib/format";

export const MON_TO_FRI = ["월", "화", "수", "목", "금"] as const;
const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"] as const;
export const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

interface MealCell {
  date: string;
  corner: MealCorner | null;
  closedReason: string;
}

export interface MealGridRow {
  row: MealRow;
  cells: MealCell[];
  /** 한 주(월~금) 내내 같은 까닭으로 쉬면 그 까닭을 돌려준다. */
  wholeWeekClosedReason: string;
}

export function shortLocationName(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  return trimmed.replace(/\s*함지마루\s*$/, "").trim() || trimmed;
}

function isRealCorner(corner: MealCorner): boolean {
  if (!corner.name || corner.name.includes("동기화")) return false;
  const items = (corner.items ?? []).filter((item) => item.trim() && !item.includes("동기화"));
  return items.length > 0;
}

function sanitizeMealDay(day: DailyMenu): DailyMenu {
  return {
    ...day,
    closed: day.closed ?? {},
    corners: (day.corners ?? [])
      .filter(isRealCorner)
      .map((corner) => ({
        ...corner,
        items: (corner.items ?? [])
          .map((item) => item.trim())
          .filter((item) => item && !item.includes("동기화")),
      })),
  };
}

function utcMs(iso: string): number {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

function addUtcDays(iso: string, delta: number): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + delta)).toISOString().slice(0, 10);
}

function weekdayUtc(iso: string): number {
  return new Date(utcMs(iso)).getUTCDay();
}

function mondayOfWeek(iso: string): string {
  const dow = weekdayUtc(iso);
  const offset = dow === 0 ? -6 : 1 - dow;
  return addUtcDays(iso, offset);
}

function nextMondayIfWeekend(iso: string): string | null {
  const dow = weekdayUtc(iso);
  if (dow === 6) return addUtcDays(iso, 2);
  if (dow === 0) return addUtcDays(iso, 1);
  return null;
}

export function shortWeekday(dateStr: string, fallback: string): string {
  const cleaned = fallback.replace(/[()요일\s]/g, "");
  if (cleaned) return cleaned.slice(0, 1);
  const [y, m, d] = dateStr.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return "";
  return WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] ?? "";
}

export function fallbackWeekRange(days: DailyMenu[]): string {
  if (days.length === 0) return "";
  const first = days[0].date;
  const last = days[days.length - 1].date;
  if (!ISO_DATE_RE.test(first) || !ISO_DATE_RE.test(last)) return "";
  return `${formatShortDate(first)} ~ ${formatShortDate(last)}`;
}

/** 월~금 다섯 날 배열을 늘 채워서 돌려준다. */
export function buildWeekDays(
  data: MealsResponse | undefined,
  activeWeek: string,
  today: string,
): DailyMenu[] {
  const byDate = new Map<string, DailyMenu>();
  for (const raw of data?.days ?? []) {
    const cleaned = sanitizeMealDay(raw);
    if (cleaned.date) byDate.set(cleaned.date, cleaned);
  }

  const baseMonday =
    (ISO_DATE_RE.test(activeWeek) ? activeWeek : "") ||
    (data?.days?.[0]?.date && ISO_DATE_RE.test(data.days[0].date)
      ? mondayOfWeek(data.days[0].date)
      : mondayOfWeek(today));

  return MON_TO_FRI.map((wk, idx) => {
    const date = addUtcDays(baseMonday, idx);
    const existing = byDate.get(date);
    return existing
      ? { ...existing, weekday: existing.weekday || wk, closed: existing.closed ?? {} }
      : { date, weekday: wk, note: "", corners: [], closed: {} };
  });
}

/** 평일이면 오늘, 토·일이면 다음 월요일, 그 밖은 월요일. */
export function defaultMealDate(weekDays: DailyMenu[], today: string): string {
  if (weekDays.length === 0) return "";
  if (weekDays.some((d) => d.date === today)) return today;
  const nextMon = nextMondayIfWeekend(today);
  if (nextMon && weekDays.some((d) => d.date === nextMon)) return nextMon;
  return weekDays[0].date;
}

/** 서버가 준 rows를 우선 쓰고, 아직 없으면 days 안의 코너에서 줄 목록을 뽑는다. */
export function resolveMealRows(data: MealsResponse | undefined, weekDays: DailyMenu[]): MealRow[] {
  const fromServer = (data?.rows ?? []).filter((r) => r && r.name?.trim());
  if (fromServer.length > 0) return fromServer;

  const seen = new Map<string, MealRow>();
  for (const day of weekDays) {
    for (const corner of day.corners) {
      if (!seen.has(corner.name)) {
        seen.set(corner.name, {
          name: corner.name,
          price: corner.price ?? "",
          time: corner.operating_time ?? "",
        });
      }
    }
    for (const closedName of Object.keys(day.closed ?? {})) {
      const trimmed = closedName.trim();
      if (trimmed && !seen.has(trimmed)) {
        seen.set(trimmed, { name: trimmed, price: "", time: "" });
      }
    }
  }
  return [...seen.values()];
}

/** 줄 × 월~금 표 자료를 만든다. 한 주 내내 같은 까닭으로 쉬는 줄은 wholeWeekClosedReason을 채운다. */
export function buildMealGrid(rows: MealRow[], weekDays: DailyMenu[]): MealGridRow[] {
  return rows.map((row) => {
    const cells: MealCell[] = weekDays.map((day) => {
      const corner = day.corners.find((c) => c.name === row.name) ?? null;
      const closedByRow = (day.closed?.[row.name] ?? "").trim();
      const closedFallback =
        !corner && !closedByRow && day.corners.length === 0 ? (day.note ?? "").trim() : "";
      return {
        date: day.date,
        corner,
        closedReason: corner ? "" : closedByRow || closedFallback,
      };
    });

    const allClosed = cells.length > 0 && cells.every((c) => !c.corner && Boolean(c.closedReason));
    const firstReason = cells[0]?.closedReason ?? "";
    const wholeWeekClosedReason =
      allClosed && cells.every((c) => c.closedReason === firstReason) ? firstReason : "";

    return { row, cells, wholeWeekClosedReason };
  });
}

/** 학교 전체 공지(notice)가 이미 어느 줄의 휴무 까닭에 들어 있으면 위 띠를 중복으로 내지 않는다. */
export function hasNoticeInGrid(notice: string, grid: MealGridRow[]): boolean {
  const norm = notice.replace(/\s+/g, " ").trim();
  if (!norm) return false;
  return grid.some(({ wholeWeekClosedReason, cells }) => {
    if (wholeWeekClosedReason && wholeWeekClosedReason.replace(/\s+/g, " ").includes(norm)) {
      return true;
    }
    return cells.some(
      (c) => Boolean(c.closedReason) && c.closedReason.replace(/\s+/g, " ").includes(norm),
    );
  });
}
