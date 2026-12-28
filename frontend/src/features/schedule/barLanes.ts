import {
  type CalendarAcademicItem,
  type CalendarSavedItem,
  daySpanCount,
  formatKoreanMonthDayWeekday,
  parseIsoDate,
  shiftIsoDate,
} from "./lanes";

const DAY_MS = 86_400_000;
/** 신청 기간이 이보다 길면 막대로 잇지 않고 마감 날에만 `… 마감`으로 그린다. */
const LONGEST_SAVED_DAYS = 14;
/** 학사일정이 이보다 길면 처음과 끝만 그린다. 몇 주짜리 막대는 하루짜리 일정과 마감 날을 묻는다. */
const LONGEST_ACADEMIC_DAYS = 7;

export const MOBILE_MAX_LANES = 6;
const DESKTOP_MAX_LANES = 7;

export type BarEvent =
  | {
      kind: "saved";
      id: string;
      start: string;
      end: string;
      label: string;
      applied: boolean;
      item: CalendarSavedItem;
    }
  | {
      kind: "academic";
      id: string;
      start: string;
      end: string;
      label: string;
      applied: false;
      item: CalendarAcademicItem;
      /** 긴 기간은 시작하는 날과 끝나는 날만 그린다 */
      edge?: "start" | "end";
    }
  | { kind: "holiday"; id: string; start: string; end: string; label: string; applied: false };

export interface CalendarHoliday {
  date: string;
  name: string;
}

export interface WeekBarSegment {
  event: BarEvent;
  /** 주 안에서의 시작 칸 (0~6) */
  startCol: number;
  /** 주 안에서의 끝 칸 (0~6) */
  endCol: number;
  /** 이 달에 보이는 첫 번째 조각인지(화면 읽기 중복 방지용) */
  isFirstInMonth: boolean;
  /** 주 안에서 놓일 줄 번호 (0부터). 두 줄짜리 아래는 반 줄에서 시작할 수 있다 */
  lane: number;
  /** 한 칸짜리는 이름이 길면 두 줄로 적는다. 높이는 막대 한 줄 반이면 된다 */
  height: 1 | 1.5;
}

export interface WeekBarLayout {
  weekDays: string[];
  visibleSegments: WeekBarSegment[];
  visibleLaneCount: number;
  overflow: number[];
  hasOverflow: boolean;
  /** 자리가 모자라 이름을 한 줄로 자른 한 칸짜리가 있다 */
  isCramped: boolean;
}

export interface DayEventSummary {
  holiday: string;
  savedLabels: string[];
  academicTitles: string[];
  totalCount: number;
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;

function savedPeriodBegin(startsAt: string | null | undefined, postedAt: string, endDay: string): string {
  const end = endDay.slice(0, 10);
  const written = startsAt?.trim().slice(0, 10) ?? "";
  if (DATE.test(written) && written <= end) return written;
  const posted = postedAt.trim().slice(0, 10);
  return DATE.test(posted) && posted <= end ? posted : "";
}

/** 신청 기간이 14일보다 긴가. 긴 신청은 막대로 잇지 않고 마감 날에만 `… 마감`으로 그린다. */
export function isLongSavedDeadline(
  startsAt: string | null | undefined,
  postedAt: string,
  endDay: string,
): boolean {
  const end = endDay.slice(0, 10);
  const begin = savedPeriodBegin(startsAt, postedAt, end);
  return Boolean(begin) && daySpanCount(begin, end) > LONGEST_SAVED_DAYS;
}

/**
 * 등록한 마감 막대가 시작하는 날. 적힌 시작일이 없으면 올라온 날부터 신청할 수 있는 것으로 본다.
 * 14일보다 길면 막대로 그리지 않고 마감 날에만 둔다.
 */
export function resolveSavedBarStart(startsAt: string | null | undefined, postedAt: string, endDay: string): string {
  const end = endDay.slice(0, 10);
  const begin = savedPeriodBegin(startsAt, postedAt, end);
  if (!begin) return end;
  return daySpanCount(begin, end) > LONGEST_SAVED_DAYS ? end : begin;
}

function normalizeDedupName(name: string): string {
  return name.trim().replace(/\s+/g, " ");
}

/**
 * 공휴일, 찜한 마감, 학사일정을 막대 항목으로 모은다. 찜과 이름, 기간이 같은 학사일정은 뺀다.
 * 학사일정끼리 겹치면 가이드가 있는 쪽을 남긴다. 찜끼리는 이름이 같아도 다른 공지라 합치지 않는다.
 */
export function buildBarEvents(
  savedItems: CalendarSavedItem[],
  academicItems: CalendarAcademicItem[],
  holidays: readonly CalendarHoliday[],
): BarEvent[] {
  const out: BarEvent[] = holidays.map(({ date, name }) => ({
    kind: "holiday",
    id: `holiday-${date}`,
    start: date,
    end: date,
    label: name,
    applied: false,
  }));
  const keyOf = (name: string, start: string, end: string) => `${normalizeDedupName(name)}|${start}|${end}`;
  const savedKeys = new Set<string>();
  for (const item of savedItems) {
    if (!item.end) continue;
    const start = item.start && item.start <= item.end ? item.start : item.end;
    savedKeys.add(keyOf(item.label, start, item.end));
    out.push({ kind: "saved", id: item.id, start, end: item.end, label: item.label, applied: item.applied, item });
  }

  const academic = new Map<string, BarEvent & { kind: "academic" }>();
  for (const item of academicItems) {
    if (!item.start) continue;
    const end = item.end >= item.start ? item.end : item.start;
    const key = keyOf(item.title, item.start, end);
    if (savedKeys.has(key) || (academic.has(key) && !item.guide)) continue;
    academic.set(key, { kind: "academic", id: item.id, start: item.start, end, label: item.title, applied: false, item });
  }
  return [...out, ...academic.values()];
}

const HAS_DEADLINE = /신청|등록|납부|평가|접수|제출/;

/**
 * 시작과 마감에 붙일 이름. `등록` → `등록금`. 좁은 칸에서 `마감`이 잘리지 않게
 * `강의평가/장학금 신청기간`은 `강의평가`와 `장학금`으로 나눈다.
 */
function edgeNames(title: string): string[] {
  const name =
    title
      .replace(/^등록$/, "등록금")
      .replace(/^(?:동계|하계)\s+(?=계절)/, "")
      .replace(/^강의\s+(?=중간\s*평가)/, "")
      .replace(/\s*기간$/, "") || title;
  return name.split("/").map((part) => part.trim().replace(/ 신청$/, "")).filter(Boolean);
}

/** 긴 학사일정을 시작과 끝의 한 칸짜리로 나눈다. */
export function splitLongAcademic(events: BarEvent[]): BarEvent[] {
  return events.flatMap((event): BarEvent[] => {
    if (event.kind !== "academic") return [event];
    // 하루짜리 칸은 좁다. `개강(학기개시일)`, `전기 학위수여식(전체)`은 핵심만 적고 나머지는 눌러서 본다
    if (event.start === event.end) {
      const short = event.label.replace(/(?<=..)\([^)]*\)$/, "").replace(/^(?:전기|후기)\s+(?=학위)/, "");
      return [{ ...event, label: short }];
    }
    if (daySpanCount(event.start, event.end) <= LONGEST_ACADEMIC_DAYS) return [event];
    const last = HAS_DEADLINE.test(event.label) ? "마감" : "종료";
    return edgeNames(event.label).flatMap((name, i): BarEvent[] => [
      { ...event, id: `${event.id}-start-${i}`, end: event.start, label: `${name} 시작`, edge: "start" },
      { ...event, id: `${event.id}-end-${i}`, start: event.end, label: `${name} ${last}`, edge: "end" },
    ]);
  });
}

/** 한글 한 글자를 1로 본 이름의 너비. 띄어쓰기와 숫자, 영문은 좁다. */
function widthInLetters(label: string): number {
  return [...label].reduce((sum, letter) => sum + (letter === " " ? 0.3 : letter < "\u0100" ? 0.65 : 1), 0);
}

/** 이번 주에 끝나는 찜, 공휴일, 학사일정의 마감, 그 밖의 찜, 학사일정 차례. */
function turnOf({ event }: WeekBarSegment, lastDay: string): number {
  if (event.kind === "saved") return event.end <= lastDay ? 0 : 2;
  if (event.kind === "academic" && event.edge === "end") return 1.5;
  return event.kind === "holiday" ? 1 : 3;
}

/** 차례대로 가장 위의 빈자리에 놓고, 쓴 줄 수를 돌려준다. 시작이 빠른 차례면 겹친 수보다 많이 쓰지 않는다. */
function stack(segments: WeekBarSegment[]): number {
  const taken: boolean[][] = [];
  let used = 0;
  for (const seg of segments) {
    // 반 줄을 한 칸으로 센다
    const cells = (lane: number) =>
      Array.from({ length: seg.height * 2 }, (_, i) => (taken[lane * 2 + i] ??= [])).flatMap((row) =>
        Array.from({ length: seg.endCol - seg.startCol + 1 }, (_, i) => ({ row, col: seg.startCol + i })),
      );
    seg.lane = 0;
    while (cells(seg.lane).some(({ row, col }) => row[col])) seg.lane += 0.5;
    for (const { row, col } of cells(seg.lane)) row[col] = true;
    used = Math.max(used, seg.lane + seg.height);
  }
  return used;
}

/**
 * 주마다 막대를 끊고 줄 번호와 넘친 수(+N)를 정한다.
 * 이번 주에 끝나는 찜은 `lanesPerWeek`보다 많아도 모두 보인다. 마감은 +N 뒤로 숨지 않는다.
 * 한 칸짜리 이름이 `wrapsAt`(한글 글자 수)보다 길고 자리가 있으면 줄 둘을 쓴다.
 */
export function layoutMonthWeekBars(
  weeks: string[][],
  events: BarEvent[],
  lanesPerWeek: number | readonly number[],
  wrapsAt: number,
): WeekBarLayout[] {
  const seen = new Set<string>();

  return weeks.map((weekDays, week) => {
    const first = parseIsoDate(weekDays[0]).utcMs;
    const last = first + 6 * DAY_MS;
    const segments: WeekBarSegment[] = [];
    for (const event of events) {
      const start = parseIsoDate(event.start).utcMs;
      const end = parseIsoDate(event.end).utcMs;
      if (end < first || start > last) continue;
      segments.push({
        event,
        startCol: Math.max(0, Math.round((start - first) / DAY_MS)),
        endCol: Math.min(6, Math.round((end - first) / DAY_MS)),
        isFirstInMonth: false,
        lane: 0,
        height: 1,
      });
    }
    const turn = (seg: WeekBarSegment) => turnOf(seg, weekDays[6]);
    segments.sort(
      (a, b) =>
        turn(a) - turn(b) ||
        Number(a.event.applied) - Number(b.event.applied) ||
        // 학사일정은 이어지는 것이 위에 있어야 주가 바뀌어도 같은 줄에 온다
        (b.endCol - b.startCol) - (a.endCol - a.startCol) ||
        a.event.start.localeCompare(b.event.start) ||
        a.event.end.localeCompare(b.event.end) ||
        a.event.label.localeCompare(b.event.label, "ko"),
    );

    const taken: boolean[][] = [];
    const mark = (lane: number, seg: WeekBarSegment, on: boolean) => {
      taken[lane] ??= [];
      for (let col = seg.startCol; col <= seg.endCol; col += 1) taken[lane][col] = on;
    };
    const isFree = (lane: number, seg: WeekBarSegment) => {
      for (let col = seg.startCol; col <= seg.endCol; col += 1) if (taken[lane]?.[col]) return false;
      return true;
    };
    for (const seg of segments) {
      while (!isFree(seg.lane, seg)) seg.lane += 1;
      mark(seg.lane, seg, true);
    }
    const lanesForDeadlines = Math.max(0, ...segments.filter((seg) => turn(seg) === 0).map((seg) => seg.lane + 1));
    const maxLanes = Math.max(typeof lanesPerWeek === "number" ? lanesPerWeek : lanesPerWeek[week], lanesForDeadlines);

    const overflow = [0, 0, 0, 0, 0, 0, 0];
    const visibleSegments = segments.filter((seg) => {
      if (seg.lane < maxLanes) return true;
      for (let col = seg.startCol; col <= seg.endCol; col += 1) overflow[col] += 1;
      return false;
    });
    // 보일 것을 정했으니 이제 가지런히 쌓는다. 먼저 시작하고 길게 이어지는 막대가 위, 하루짜리는 그 아래에 붙는다
    const inOrder = [...visibleSegments].sort((a, b) => a.startCol - b.startCol || b.endCol - a.endCol);
    const isLong = (seg: WeekBarSegment) => seg.startCol === seg.endCol && widthInLetters(seg.event.label) > wrapsAt;
    for (const seg of visibleSegments) {
      if (!isLong(seg)) continue;
      seg.height = 1.5;
      if (stack(inOrder) > maxLanes) seg.height = 1; // 다른 일정을 밀어내면서까지 늘리지 않는다
    }
    stack(inOrder);

    for (const seg of visibleSegments) {
      seg.isFirstInMonth = !seen.has(seg.event.id);
      seen.add(seg.event.id);
    }
    return {
      weekDays,
      visibleSegments,
      visibleLaneCount: Math.max(0, ...visibleSegments.map((seg) => seg.lane + seg.height)),
      overflow,
      hasOverflow: overflow.some((n) => n > 0),
      isCramped: visibleSegments.some((seg) => seg.height === 1 && isLong(seg)),
    };
  });
}

/** 데스크톱 한 주에 필요한 높이(rem). WeekBars와 MonthCalendar의 칸 크기와 같아야 한다. */
function weekHeightRem({ visibleLaneCount, hasOverflow }: WeekBarLayout): number {
  const bars = visibleLaneCount ? visibleLaneCount * 1.375 + (visibleLaneCount - 1) * 0.1875 : 0;
  return 0.0625 + 2.375 + bars + (hasOverflow ? 1.25 : 0) + 0.375; // 윗선, 날짜, 막대, +N, 아래 여백
}

/**
 * 달력 높이(rem)에 들어가는 만큼 줄을 보인다. 한 주에 한 줄씩에서 시작해, 숨은 일정이 있는 주부터
 * 한 줄씩 더 준다. 한가한 주가 남긴 높이를 바쁜 주가 쓴다. 높이를 모르면 다 보인다.
 * 이번 주 마감만으로 높이가 넘치면 그대로 두고 달력 안에서 넘겨 본다.
 */
export function fitMonthWeekBars(
  weeks: string[][],
  events: BarEvent[],
  heightRem: number | null,
  wrapsAt: number,
): WeekBarLayout[] {
  if (heightRem === null) return layoutMonthWeekBars(weeks, events, DESKTOP_MAX_LANES, wrapsAt);
  let lanes = weeks.map(() => 1);
  let best = layoutMonthWeekBars(weeks, events, lanes, wrapsAt);
  const isFull = new Set<number>();
  for (;;) {
    const next = weeks
      .map((_, week) => week)
      .filter((week) => !isFull.has(week) && lanes[week] < DESKTOP_MAX_LANES)
      .filter((week) => best[week].hasOverflow || best[week].isCramped)
      .sort((a, b) => Number(best[b].hasOverflow) - Number(best[a].hasOverflow) || lanes[a] - lanes[b] || a - b)[0];
    if (next === undefined) return best;
    const wider = lanes.map((n, week) => (week === next ? n + 1 : n));
    const tried = layoutMonthWeekBars(weeks, events, wider, wrapsAt);
    if (tried.reduce((sum, week) => sum + weekHeightRem(week), 0) <= heightRem) {
      lanes = wider;
      best = tried;
    } else {
      isFull.add(next);
    }
  }
}

/** 날짜 단추의 화면 읽기 이름과 일정 여부에 쓸 날짜별 요약을 만든다. */
export function summarizeMonthDays(
  weeks: string[][],
  barEvents: BarEvent[],
  holidays: readonly CalendarHoliday[],
): Map<string, DayEventSummary> {
  const out = new Map<string, DayEventSummary>();
  const flatDays = weeks.flat();
  if (flatDays.length === 0) return out;

  const minDay = flatDays[0];
  const maxDay = flatDays[flatDays.length - 1];

  const ensure = (day: string): DayEventSummary => {
    let found = out.get(day);
    if (!found) {
      found = {
        holiday: "",
        savedLabels: [],
        academicTitles: [],
        totalCount: 0,
      };
      out.set(day, found);
    }
    return found;
  };

  for (const { date, name } of holidays) {
    if (date >= minDay && date <= maxDay) ensure(date).holiday = name;
  }

  for (const ev of barEvents) {
    if (ev.kind === "holiday") continue;
    if (ev.end < minDay || ev.start > maxDay) continue;
    const start = ev.start < minDay ? minDay : ev.start;
    const end = ev.end > maxDay ? maxDay : ev.end;
    const span = daySpanCount(start, end);
    for (let i = 0; i < span; i += 1) {
      const day = i === 0 ? start : shiftIsoDate(start, i);
      const s = ensure(day);
      if (ev.kind === "saved") {
        s.savedLabels.push(ev.applied ? `${ev.label}(완료)` : ev.label);
      } else {
        s.academicTitles.push(ev.label);
      }
      s.totalCount += 1;
    }
  }
  return out;
}

/** 날짜 단추의 화면 읽기 이름. 막대를 조각마다 되풀이하지 않고 그날 걸려 있는 일정을 담는다. */
export function buildDayAriaLabel(
  day: string,
  summary: DayEventSummary | undefined,
): string {
  const parts = [formatKoreanMonthDayWeekday(day)];
  if (summary?.holiday) parts.push(summary.holiday);
  if (!summary || summary.totalCount === 0) return parts.join(", ");

  if (summary.savedLabels.length > 0) {
    const head = summary.savedLabels.slice(0, 2).join(", ");
    const rest = summary.savedLabels.length - 2;
    parts.push(rest > 0 ? `등록한 마감 ${head} 외 ${rest}건` : `등록한 마감 ${head}`);
  }
  if (summary.academicTitles.length > 0) {
    const head = summary.academicTitles.slice(0, 2).join(", ");
    const rest = summary.academicTitles.length - 2;
    parts.push(rest > 0 ? `학사일정 ${head} 외 ${rest}건` : `학사일정 ${head}`);
  }
  return parts.join(", ");
}
