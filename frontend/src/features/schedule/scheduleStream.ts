import { currentStep, hasOpened, taskSlotDate, taskTitle } from "@/features/term/termText";
import type { GuidePeriod, TermTask, TermView } from "@/shared/api/types";
import { nowInSeoul } from "@/shared/lib/format";
import type { AcademicItem } from "./agendaData";
import {
  formatAcademicTitle,
  isHiddenAcademicEvent,
  isListExcludedAcademicEvent,
  parseIsoDate,
} from "./lanes";

export type ScheduleDayItem =
  | { kind: "task"; task: TermTask }
  | { kind: "academic"; item: AcademicItem };

export interface ScheduleDayGroup {
  day: string;
  items: ScheduleDayItem[];
}

export interface ScheduleMonthGroup {
  monthKey: string;
  label: string;
  days: ScheduleDayGroup[];
}

export interface ScheduleStreamData {
  /** 1. 마감이 지났는데 했는지 적지 않은 일 */
  needsAnswer: TermTask[];
  /** 2. 이미 시작했고 끝나는 날이 남은 학사일정 */
  ongoing: AcademicItem[];
  /** 3. 달마다 날짜순으로 섞은 내 일정과 학사일정 */
  months: ScheduleMonthGroup[];
  /** 4. 알림을 켠 예정 공지와 날이 정해지지 않은 기다림 */
  upcoming: TermTask[];
  /** 5. 끝낸 일(접어 둔다) */
  finished: TermTask[];
  isEmpty: boolean;
}

interface DaySpan {
  start: string;
  end: string;
}

/** 서버 응답이 없을 때도 이번 학기 끝 날(`Term.ends_on`)과 같은 범위를 잡는다. */
export function defaultTermEndsOn(today: string): string {
  const { year, monthIndex } = parseIsoDate(today);
  const month = monthIndex + 1;
  if (month >= 11) return `${year + 1}-04-30`;
  return month < 5 ? `${year}-04-30` : `${year}-10-31`;
}

function spansOfPeriod(period: GuidePeriod | null | undefined): DaySpan[] {
  if (!period) return [];
  const out: DaySpan[] = [];
  const add = (rawStart: string, rawEnd: string) => {
    const start = (rawStart || rawEnd).slice(0, 10);
    const end = (rawEnd || rawStart).slice(0, 10);
    if (start && end) out.push(end >= start ? { start, end } : { start: end, end: start });
  };
  add(period.starts_on || period.starts_at, period.ends_at);
  for (const part of period.parts) add(part.starts_at, part.ends_at);
  return out;
}

function spansOfTask(task: TermTask): DaySpan[] {
  const out: DaySpan[] = [...spansOfPeriod(task.next)];
  for (const step of task.steps) {
    out.push(...spansOfPeriod(step.when));
    if (step.ended_at) {
      const ended = step.ended_at.slice(0, 10);
      if (ended) out.push({ start: ended, end: ended });
    }
  }
  return out;
}

/**
 * 학사일정 하나가 어떤 가이드 할 일과 같은 일인지 열쇠 후보를 찾는다.
 * 두 일정이 `/`로 묶인 줄이거나 추가·정정처럼 다른 일정이면 비워서 둘 다 남긴다.
 */
function matchingJourneyKeys(event: AcademicItem): string[] {
  const clean = formatAcademicTitle(event.title);
  if (!clean || clean.includes("/")) return [];
  if (/계절|추가|정정|변경|포기|취소|분할|대학원|신입생/.test(clean)) {
    return event.guide ? [`${event.guide.theme}/${event.guide.id}`] : [];
  }
  const core = clean
    .replace(/\s*\((?:재학생?|복학생?|[1-6](?:~[1-6])?(?:\([1-6]\))?학년)\)\s*$/, "")
    .trim();
  if (/^(?:본\s*)?등록(?:금)?(?:\s*(?:본\s*)?납부)?(?:\s*기간)?$/.test(core)) {
    return ["tuition/pay", "leave/return", "grad/delay"];
  }
  if (/^(?:[1-6]~[1-6](?:\([1-6]\))?학년\s*)?(?:본\s*)?수강\s*신청(?:\s*기간)?$/.test(core)) {
    return ["enroll/apply", "leave/return"];
  }
  if (/^복학\s*신청(?:\s*기간)?$/.test(core)) {
    return ["leave/return"];
  }
  if (/^(?:일반\s*)?휴학\s*신청(?:\s*기간)?$/.test(core)) {
    return ["leave/leave", "tuition/refund"];
  }
  return event.guide ? [`${event.guide.theme}/${event.guide.id}`] : [];
}

function overlaps(a: DaySpan, b: DaySpan): boolean {
  return a.start <= b.end && b.start <= a.end;
}

/**
 * 할 일과 열쇠가 같고 날짜가 겹치는 학사일정은 하나로 합치기 위해 뺀다. 확실하지 않으면 둘 다 둔다.
 * 완료된 할 일도 같은 기간의 학사일정이 미완료처럼 다시 뜨지 않도록 계속 숨긴다.
 */
export function isMergedAcademicEvent(event: AcademicItem, tasks: readonly TermTask[]): boolean {
  const keys = matchingJourneyKeys(event);
  if (keys.length === 0) return false;
  const eventSpan: DaySpan = {
    start: event.start.slice(0, 10),
    end: (event.end >= event.start ? event.end : event.start).slice(0, 10),
  };
  return tasks.some((task) => {
    if (task.kind !== "guide") return false;
    const journeyKey = task.key.split(":")[0] ?? "";
    if (!keys.includes(journeyKey)) return false;
    return spansOfTask(task).some((span) => overlaps(span, eventSpan));
  });
}

function taskOrderMoment(task: TermTask, now: string): string {
  const step = currentStep(task);
  const when = step?.when ?? task.next;
  if (!when) return step?.news?.posted_at ?? "9999";
  if (hasOpened(when, now)) return when.ends_at || when.starts_at;
  return when.starts_at || when.starts_on || when.ends_at;
}

/** 내 일정, 학사일정, 예정 공지, 완료를 한 줄기 목록 자료로 만든다. */
export function buildScheduleStream({
  view,
  academic = [],
  student = null,
  watchedIds,
  now = nowInSeoul(),
}: {
  view?: TermView | null;
  academic?: readonly AcademicItem[];
  student?: { enrollment?: string; grade?: number } | null;
  watchedIds?: ReadonlySet<string>;
  now?: string;
}): ScheduleStreamData {
  const today = now.slice(0, 10);
  const termEndsOn = view?.term.ends_on || defaultTermEndsOn(today);
  const nowTasks = view?.now ?? [];
  const waitingTasks = view?.waiting ?? [];
  const finished = view?.finished ?? [];
  const allTasks = [...nowTasks, ...waitingTasks, ...finished];

  const needsAnswer = nowTasks.filter((task) => task.needs_answer);
  const upcoming: TermTask[] = [];
  const byDay = new Map<string, { tasks: TermTask[]; academic: AcademicItem[] }>();
  const ensureDay = (day: string) => {
    let bucket = byDay.get(day);
    if (!bucket) {
      bucket = { tasks: [], academic: [] };
      byDay.set(day, bucket);
    }
    return bucket;
  };

  for (const task of [...nowTasks, ...waitingTasks]) {
    if (task.needs_answer) continue;
    if (task.kind === "coming") {
      upcoming.push(task);
      continue;
    }
    const slot = taskSlotDate(task, now);
    if (slot) {
      ensureDay(slot).tasks.push(task);
      continue;
    }
    const isWatchedBell = task.bell?.kind === "watch" && Boolean(watchedIds?.has(task.bell.id));
    if (task.is_mine || isWatchedBell) {
      upcoming.push(task);
    }
  }

  const ongoing: AcademicItem[] = [];
  const seenAcademic = new Set<string>();
  for (const raw of academic) {
    const end = raw.end >= raw.start ? raw.end : raw.start;
    if (end < today || raw.start > termEndsOn) continue;
    if (isHiddenAcademicEvent(raw.title, student) || isListExcludedAcademicEvent(raw.title)) continue;
    const item: AcademicItem = { ...raw, end };
    if (isMergedAcademicEvent(item, allTasks)) continue;
    const dedupKey = `${formatAcademicTitle(item.title).trim()}|${item.start}|${item.end}`;
    if (seenAcademic.has(dedupKey)) continue;
    seenAcademic.add(dedupKey);
    if (item.start < today) {
      ongoing.push(item);
    } else {
      ensureDay(item.start).academic.push(item);
    }
  }

  ongoing.sort(
    (a, b) =>
      a.end.localeCompare(b.end) ||
      a.start.localeCompare(b.start) ||
      a.title.localeCompare(b.title, "ko"),
  );

  const sortedDays = [...byDay.entries()].sort(([a], [b]) => a.localeCompare(b));
  const byMonth = new Map<string, ScheduleDayGroup[]>();

  for (const [day, bucket] of sortedDays) {
    bucket.tasks.sort(
      (a, b) =>
        (a.standing === "now" ? 0 : 1) - (b.standing === "now" ? 0 : 1) ||
        taskOrderMoment(a, now).localeCompare(taskOrderMoment(b, now)) ||
        taskTitle(a).localeCompare(taskTitle(b), "ko"),
    );
    bucket.academic.sort(
      (a, b) => a.end.localeCompare(b.end) || a.title.localeCompare(b.title, "ko"),
    );
    const items: ScheduleDayItem[] = [
      ...bucket.tasks.map((task): ScheduleDayItem => ({ kind: "task", task })),
      ...bucket.academic.map((item): ScheduleDayItem => ({ kind: "academic", item })),
    ];
    if (items.length === 0) continue;
    const monthKey = day.slice(0, 7);
    const list = byMonth.get(monthKey) ?? [];
    list.push({ day, items });
    byMonth.set(monthKey, list);
  }

  const months: ScheduleMonthGroup[] = [...byMonth.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([monthKey, days]) => {
      const { year, monthIndex } = parseIsoDate(`${monthKey}-01`);
      return {
        monthKey,
        label: `${year}년 ${monthIndex + 1}월`,
        days,
      };
    });

  const isEmpty =
    needsAnswer.length === 0 &&
    ongoing.length === 0 &&
    months.length === 0 &&
    upcoming.length === 0 &&
    finished.length === 0;

  return {
    needsAnswer,
    ongoing,
    months,
    upcoming,
    finished,
    isEmpty,
  };
}
