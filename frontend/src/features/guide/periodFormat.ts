import {
  clockWords,
  dayDiff,
  deadlineStatus,
  dueLabel,
  formatDay,
  formatShortDate,
  isBeforeStart,
  meaningfulEndTime,
  meaningfulStartTime,
  nowInSeoul,
  weekdayOf,
} from "@/shared/lib/format";
import type { GuidePeriod } from "./types";

type Part = GuidePeriod["parts"][number];

const ISO_DAY_RE = /^\d{4}-\d{2}-\d{2}$/;

function isoDay(raw: string | null | undefined): string {
  const sliced = (raw ?? "").trim().slice(0, 10);
  return ISO_DAY_RE.test(sliced) ? sliced : "";
}

/** 여는 시각과 닫는 시각을 말로. 뜻 없는 시각(00:00, 23:59)은 빈 글자다. */
function startWords(raw: string | null | undefined, compact = false): string {
  return clockWords(meaningfulStartTime(raw), compact);
}

function endWords(raw: string | null | undefined, compact = false): string {
  return clockWords(meaningfulEndTime(raw), compact);
}

/** 하루짜리 창(대표 카드): `10시~15시`, `10시 30분~15시` */
function formatHeroWindow(startsAt: string, endsAt: string): string {
  const from = startWords(startsAt);
  const to = endWords(endsAt);
  if (from && to) return from === to ? from : `${from}~${to}`;
  if (from) return `${from}부터`;
  return to ? `${to} 마감` : "";
}

/** 하루짜리 창(단계 오른쪽): `10~15시`, `10:30~15시`, `15시` */
function formatStepWindow(startsAt: string, endsAt: string): string {
  const from = startWords(startsAt, true);
  const to = endWords(endsAt, true);
  if (from && to) {
    if (from === to) return from;
    // 둘 다 정각이면 `시`를 한 번만 쓴다
    return from.endsWith("시") && to.endsWith("시") ? `${from.slice(0, -1)}~${to}` : `${from}~${to}`;
  }
  if (from) return `${from}~`;
  return to;
}

function shortDay(day: string): string {
  return `${formatShortDate(day)} (${weekdayOf(day)})`;
}

function daysLater(days: number): string {
  return days === 1 ? "내일" : `D-${days}`;
}

/** 여는 시각이 있으면 시각까지, 없으면 날로 본다. */
function hasOpened(startsAt: string, start: string, today: string, now: string): boolean {
  if (!start) return true;
  if (start > today) return false;
  if (start < today) return true;
  return meaningfulStartTime(startsAt) ? !isBeforeStart(startsAt, now) : true;
}

/** 갈린 날의 하나는 하루다. 여는 날이 끝나는 날과 다르면 갈린 날이 아니라 기간이다. */
function isOneDay(part: Part): boolean {
  const start = isoDay(part.starts_at);
  return !start || start === isoDay(part.ends_at);
}

function leftParts(when: GuidePeriod, now: string): Part[] {
  return when.parts.filter((part) => isoDay(part.ends_at) && !deadlineStatus(part.ends_at, now).isClosed);
}

/** 남은 첫 날 하나를 한 마감으로 본다. 이름이 다른 기간이 `parts`로 왔을 때 날을 합치지 않는다. */
function asOneDeadline(when: GuidePeriod, part: Part): GuidePeriod {
  const starts = part.starts_at.trim();
  return { ...when, starts_at: starts, starts_on: starts.slice(0, 10), ends_at: part.ends_at, parts: [] };
}

/**
 * 단과대학마다 하루씩 갈린 날. 기간으로 합쳐 보이면 남의 날에 신청하러 간다.
 * 날은 끝나는 날로 따진다. `오늘`은 남은 첫 날이 오늘일 때만 쓴다.
 */
function formatSplitDays(left: Part[], today: string, small: string, now: string): HeroPeriodCopy {
  const [next] = left;
  const day = isoDay(next.ends_at);
  const startClock = startWords(next.starts_at);
  const endClock = endWords(next.ends_at);
  if (day <= today) {
    if (startClock && !hasOpened(next.starts_at, day, today, now)) {
      // 큰 말에 시각을 쓰면 다른 단과대학 학생도 자기 날로 안다
      const window = endClock ? `${startClock}~${endClock}` : `${startClock}에 열려요`;
      return { headline: "오늘", sub: [window, next.name].filter(Boolean) };
    }
    // 시각을 앞에 둔다. 단과대학 이름이 길어 줄이 바뀌어도 시각이 `10시` / `~15시`로 갈리지 않는다
    return { headline: "오늘", sub: [endClock && `${endClock} 마감`, next.name].filter(Boolean) };
  }
  const last = isoDay(left[left.length - 1].ends_at);
  const sameMonth = day.slice(0, 7) === last.slice(0, 7);
  const until = day === last ? "" : sameMonth ? `~${Number(last.slice(8))}일` : `~${formatDay(last)}`;
  const from = until && sameMonth ? formatDay(day).replace(/일$/, "") : formatDay(day);
  return {
    headline: `${from}${until}`,
    sub: [daysLater(dayDiff(today, day)), small.trim()].filter(Boolean),
  };
}

/**
 * 단계 안에서 갈린 날을 한 줄씩 보일 때 쓴다. 하루짜리면 `2.18 (목) 10시~15시`.
 * 여러 날이면 끝만 쓴다(`~1.7 (목) 18시`). 끝나는 날에 여는 시각을 붙이면 그날 여는 것으로 읽힌다.
 */
export function formatPartDay(part: Part): string {
  const end = isoDay(part.ends_at);
  if (!end) return "";
  if (!isOneDay(part)) return [`~${shortDay(end)}`, endWords(part.ends_at, true)].filter(Boolean).join(" ");
  const from = startWords(part.starts_at, true);
  const to = endWords(part.ends_at, true);
  const clock = from && to ? (from === to ? from : `${from}~${to}`) : from ? `${from}~` : to;
  return [shortDay(end), clock].filter(Boolean).join(" ");
}

export interface HeroPeriodCopy {
  headline: string;
  /** 작은 말의 조각들 */
  sub: string[];
}

/**
 * 대표 날짜 카드의 큰 말과 작은 말을 만든다. 날 셈과 시각은 `shared/lib/format.ts`가 맡고 여기서는 말만 고른다.
 * - 열리기 전: `2월 1일에 열려요` / `D-35`, `2.26 (금)까지`, 그날이면 `오늘 10시에 열려요`
 * - 하루짜리: `2월 22일` / `10시~15시`, `D-56`
 * - 열려 있음: `1월 7일까지` / `18시 마감`, `D-11`, 마지막 날이면 `오늘까지` / `18시 마감`
 * - 마지막 날 시각이 지남: `마감` / `1.7 (목) 18시`
 * - 단과대학마다 갈림: `2월 18~19일` / `D-52`, `…`, 그날 열리기 전이면 `오늘` / `10시~15시`, `인공지능융합대학`, 열린 뒤면 `오늘` / `15시 마감`, `인공지능융합대학`
 * - 갈린 날이 하루짜리가 아님: 남은 첫 것을 하나의 마감으로 그린다
 * - 날짜 없음(또는 지남): `big` / `small`
 */
export function formatHeroPeriod(
  when: GuidePeriod | null | undefined,
  today: string,
  big: string,
  small: string,
  now = nowInSeoul(),
): HeroPeriodCopy {
  const fallback = { headline: big.trim(), sub: [small.trim()].filter(Boolean) };
  if (!when) return fallback;
  let one = when;
  if (when.parts.length > 1) {
    const left = leftParts(when, now);
    if (left.length === 0) return fallback;
    if (left.every(isOneDay)) return formatSplitDays(left, today, small, now);
    one = asOneDeadline(when, left[0]);
  }

  const copy = formatOneDeadline(one, today, now) ?? fallback;
  const note = one.note.trim();
  return note && copy !== fallback ? { ...copy, sub: [note, ...copy.sub] } : copy;
}

function formatOneDeadline(when: GuidePeriod, today: string, now: string): HeroPeriodCopy | null {
  const startsAt = when.starts_at.trim() || when.starts_on;
  const start = isoDay(when.starts_on) || isoDay(when.starts_at);
  const end = isoDay(when.ends_at);
  if (!end || end < today) return null;

  const endClock = endWords(when.ends_at);
  if (deadlineStatus(when.ends_at, now).isClosed) {
    return { headline: "마감", sub: [[shortDay(end), endClock].filter(Boolean).join(" ")] };
  }

  const oneDay = start === end;
  const closing = endClock ? `${endClock} 마감` : "";
  if (oneDay && start > today) {
    return {
      headline: formatDay(start),
      sub: [formatHeroWindow(startsAt, when.ends_at), daysLater(dayDiff(today, start))]
        .filter(Boolean),
    };
  }

  if (!hasOpened(startsAt, start, today, now)) {
    const until = oneDay ? endClock : shortDay(end);
    const openClock = startWords(startsAt);
    return {
      headline:
        start === today && openClock
          ? `오늘 ${openClock}에 열려요`
          : `${formatDay(start)}에 열려요`,
      sub: [start > today ? daysLater(dayDiff(today, start)) : "", until && `${until}까지`]
        .filter(Boolean),
    };
  }

  if (dayDiff(today, end) === 0) {
    return { headline: oneDay && !closing ? "오늘" : "오늘까지", sub: [closing || shortDay(end)] };
  }
  // 시각은 앞에 말로 적었다. 남은 날에는 다시 붙이지 않는다
  return {
    headline: `${formatDay(end)}까지`,
    sub: [closing || `${weekdayOf(end)}요일 마감`, dueLabel(when.ends_at, now, { time: false })],
  };
}

function formatOnePeriod(when: GuidePeriod): string {
  const startsAt = when.starts_at.trim() || when.starts_on;
  const start = isoDay(when.starts_on) || isoDay(when.starts_at);
  const end = isoDay(when.ends_at);
  const endClock = endWords(when.ends_at, true);
  const endSuffix = endClock ? ` ${endClock}` : "";
  if (start && end) {
    if (start === end) {
      return [formatShortDate(start), formatStepWindow(startsAt, when.ends_at)].filter(Boolean).join(" ");
    }
    return `${formatShortDate(start)} ~ ${formatShortDate(end)}${endSuffix}`;
  }
  if (end) return `~ ${formatShortDate(end)}${endSuffix}`;
  if (start) return `${formatShortDate(start)}~`;
  return "";
}

/**
 * 단계 오른쪽 날짜. 하루짜리면 `2.22 10~15시`, 기간이면 `2.1 ~ 2.26`, 마감만 있으면 `~ 1.7 18시`, 없으면 `when_text`.
 * 갈린 날이면 날만 잇는다(`2.18 ~ 2.19`). 시각은 아래 표에 날마다 적는다.
 */
export function formatStepPeriod(
  when: GuidePeriod | null | undefined,
  whenText?: string,
  now = nowInSeoul(),
): string {
  if (when) {
    let label = "";
    if (when.parts.length > 1) {
      const left = leftParts(when, now);
      const days = left.map((part) => isoDay(part.ends_at));
      if (left.length > 0 && left.every(isOneDay)) {
        const [first, last] = [days[0], days[days.length - 1]];
        label = first === last ? formatShortDate(first) : `${formatShortDate(first)} ~ ${formatShortDate(last)}`;
      } else if (left.length > 0) {
        label = formatOnePeriod(asOneDeadline(when, left[0]));
      }
    } else {
      label = formatOnePeriod(when);
    }
    if (label) return label;
  }
  return whenText?.trim() ?? "";
}
