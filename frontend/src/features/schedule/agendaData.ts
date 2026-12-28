import { cardTitle, deadlineName, plainName } from "@/features/notices/noticeFacts";
import { registeredOf } from "@/features/notices/savedRecord";
import type { BookmarkRecord, GuideRef, NoticeSummary, SavedDeadline } from "@/shared/api/types";
import { dayDiff, deadlineStatus, formatDueTime } from "@/shared/lib/format";
import { isLongSavedDeadline, resolveSavedBarStart } from "./barLanes";
import {
  type CalendarAcademicItem,
  type CalendarSavedItem,
  formatAcademicEndShort,
  formatAcademicTitle,
  formatSavedPillLabel,
} from "./lanes";

export type ScheduleTab = "saved" | "calendar";

export interface AcademicItem {
  title: string;
  start: string;
  end: string;
  guide?: GuideRef | null;
}

/** 달력에서 날을 눌렀을 때 시트와 오른쪽 칸에 그릴 등록한 마감 한 줄. */
export interface DayNoticeEntry {
  entryKey: string;
  noticeId: string;
  notice: NoticeSummary;
  startDay: string;
  endsAt: string;
  deadlineLabel: string;
  isApplied: boolean;
  timeText: string;
  labelText: string;
  note: string[];
}

/** 주소에서 어느 탭인지 읽는다. 날짜만 붙은 주소는 달력을 편다. */
export function parseScheduleTab(params: URLSearchParams): ScheduleTab {
  if (params.get("view") === "calendar") return "calendar";
  return params.has("date") && !params.has("task") ? "calendar" : "saved";
}

/** 마감일과 화면의 오늘(YYYY-MM-DD)로 남은 날과 마감 여부를 계산한다. */
export function computeDdayFromToday(endsAt: string, today: string): { dday: number; isClosed: boolean } {
  const dday = dayDiff(today, endsAt);
  if (dday < 0) return { dday, isClosed: true };
  if (dday > 0) return { dday, isClosed: false };
  return { dday: 0, isClosed: endsAt.length > 10 ? deadlineStatus(endsAt).isClosed : false };
}

export function parseValidIsoDate(raw: string | null): string | null {
  if (!raw) return null;
  const match = raw.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 2000 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) return null;
  const d = new Date(Date.UTC(year, month - 1, day));
  if (d.getUTCFullYear() !== year || d.getUTCMonth() !== month - 1 || d.getUTCDate() !== day) return null;
  return `${match[1]}-${match[2]}-${match[3]}`;
}

function isActionableDeadline(b: BookmarkRecord, endsAt: string): boolean {
  const primary = b.notice.primary_deadline;
  return primary?.ends_at === endsAt ? primary.is_actionable : true;
}

function deadlineStartsAt(b: BookmarkRecord, d: SavedDeadline): string | null {
  if (d.starts_at !== undefined) return d.starts_at.trim() || null;
  const primary = b.notice.primary_deadline;
  if (primary?.starts_at && primary.ends_at === d.ends_at) return primary.starts_at;
  return null;
}

function noticeForDay(b: BookmarkRecord, isClosed: boolean): NoticeSummary {
  const base = b.notice;
  const closed = isClosed || base.is_closed;
  return base.bookmarked && base.is_closed === closed
    ? base
    : { ...base, bookmarked: true, is_closed: closed };
}

function buildDayNote(
  startsAt: string | null | undefined,
  endsAt: string,
  rawLabel: string,
  alwaysShowLabel: boolean,
  isActionable: boolean,
): { timeText: string; labelText: string; note: string[] } {
  const timeText = endsAt ? formatDueTime(startsAt, endsAt, { event: !isActionable }) : "";
  const trimmed = rawLabel.trim();
  let labelText = "";
  if (trimmed && trimmed !== "원문 확인") {
    if (alwaysShowLabel) {
      labelText = plainName(trimmed);
    } else {
      const normalized = deadlineName(trimmed);
      if (normalized !== "신청 마감") labelText = normalized;
    }
  }
  return { timeText, labelText, note: [timeText, labelText].filter(Boolean) };
}

/**
 * 달력에서 누른 날(`day`)에 걸린 등록 마감을 추린다.
 * 그날 끝나는 것이 맨 위이고, 한 공지에 마감이 여럿이면 합치지 않고 줄마다 마감 이름을 적는다.
 */
export function buildDayNoticeEntries(
  saved: readonly BookmarkRecord[],
  day: string,
  today: string,
): DayNoticeEntry[] {
  const out: DayNoticeEntry[] = [];
  for (const b of saved) {
    const list = registeredOf(b);
    const hasMany = list.length > 1;
    for (const d of list) {
      const endsAt = d.ends_at;
      const endDay = endsAt.slice(0, 10);
      const isActionable = isActionableDeadline(b, endsAt);
      const startsAt = deadlineStartsAt(b, d);
      const startDay = hasMany
        ? endDay
        : resolveSavedBarStart(startsAt, isActionable ? b.notice.posted_at : "", endsAt);
      if (startDay > day || day > endDay) continue;
      const status = computeDdayFromToday(endsAt, today);
      const closed = status.isClosed || b.notice.is_closed;
      const dayNote = buildDayNote(startsAt, endsAt, d.label, hasMany, isActionable);
      out.push({
        entryKey: `${b.notice_id}::${d.label}::${endsAt}`,
        noticeId: b.notice_id,
        notice: noticeForDay(b, closed),
        startDay,
        endsAt,
        deadlineLabel: d.label,
        isApplied: Boolean(d.done_at),
        timeText: dayNote.timeText,
        labelText: dayNote.labelText,
        note: dayNote.note,
      });
    }
  }
  return out.sort(
    (a, b) =>
      (a.endsAt.slice(0, 10) === day ? 0 : 1) - (b.endsAt.slice(0, 10) === day ? 0 : 1) ||
      Number(a.isApplied) - Number(b.isApplied) ||
      a.endsAt.localeCompare(b.endsAt) ||
      a.notice.title.localeCompare(b.notice.title, "ko") ||
      a.deadlineLabel.localeCompare(b.deadlineLabel, "ko"),
  );
}

const BARE_NAME = /신청|접수|제출|서류|모집|등록|마감|\d차|학년|대학(?:원)?$|재학생|신입생|편입생|전체/;

function oneOfMany(title: string, label: string): string {
  const said = deadlineName(label);
  // 괄호와 쉼표로 늘어놓은 것은 누구의 날인지다. 무슨 일인지는 `수강신청` 같은 끝말에 있다
  const whole = said.includes(",") ? said.replace(/\s*\([^)]*\)/g, "") : said;
  const what = whole.split(" ").at(-1) ?? "";
  if (/학년|,/.test(whole) && /.(?:신청|정정|포기)$/.test(what)) return what;
  const part = whole.split(",")[0].trim();
  if (!BARE_NAME.test(part)) return part;
  const name = formatSavedPillLabel(title);
  const short = name
    .replace(/\([^)]*\)/g, " ")
    .replace(/\s*(?:학생\s*)?(?:신청|접수|모집)(?:\s*기간)?\s*$/, "")
    .replace(/\s+/g, " ")
    .trim();
  const head = short.length > 1 ? short : name;
  const lastWord = head.split(" ").at(-1) ?? "";
  if (lastWord && (part === lastWord || part.startsWith(`${lastWord} `))) {
    return `${head.slice(0, head.length - lastWord.length).trim()} ${part}`.trim();
  }
  return `${head} ${part}`;
}

function withDeadlineWord(label: string): string {
  return label.endsWith("마감") ? label : `${label} 마감`;
}

function dayItemsOf(b: BookmarkRecord, list: SavedDeadline[], fullTitle: string): CalendarSavedItem[] {
  const days = [...new Set(list.map((d) => d.ends_at.slice(0, 10)))];
  return days.map((day) => {
    const same = list.filter((d) => d.ends_at.startsWith(day));
    const left = same.filter((d) => !d.done_at);
    const shown = left.length > 0 ? left : same;
    const name = shown.length === 1 ? oneOfMany(fullTitle, shown[0].label) : formatSavedPillLabel(fullTitle);
    return {
      kind: "saved",
      id: `saved-${b.notice_id}-${day}`,
      noticeId: b.notice_id,
      start: day,
      end: day,
      endsAt: shown[0].ends_at,
      label: withDeadlineWord(name),
      fullTitle,
      applied: left.length === 0,
    };
  });
}

export function toCalendarSavedItems(saved: BookmarkRecord[]): CalendarSavedItem[] {
  const out: CalendarSavedItem[] = [];
  for (const b of saved) {
    const list = registeredOf(b);
    if (list.length === 0) continue;
    const fullTitle = cardTitle(b.notice);
    if (list.length > 1) {
      out.push(...dayItemsOf(b, list, fullTitle));
      continue;
    }
    const [d] = list;
    const end = d.ends_at.slice(0, 10);
    const startsAt = deadlineStartsAt(b, d);
    const postedAt = isActionableDeadline(b, d.ends_at) ? b.notice.posted_at : "";
    const name = formatSavedPillLabel(fullTitle);
    out.push({
      kind: "saved",
      id: `saved-${b.notice_id}-${d.ends_at}`,
      noticeId: b.notice_id,
      start: resolveSavedBarStart(startsAt, postedAt, end),
      end,
      endsAt: d.ends_at,
      label: isLongSavedDeadline(startsAt, postedAt, end) ? withDeadlineWord(name) : name,
      fullTitle,
      applied: Boolean(d.done_at),
    });
  }
  return out;
}

export function toCalendarAcademicItems(academic: AcademicItem[]): CalendarAcademicItem[] {
  return academic.map((e, i) => {
    const end = e.end >= e.start ? e.end : e.start;
    return {
      kind: "academic",
      id: `academic-${e.start}-${i}`,
      start: e.start,
      end,
      title: formatAcademicTitle(e.title),
      endShort: formatAcademicEndShort(e.start, end),
      guide: e.guide ?? null,
    };
  });
}
