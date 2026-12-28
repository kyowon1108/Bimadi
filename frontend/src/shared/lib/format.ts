const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"] as const;

/** 한국 시간 기준 오늘(YYYY-MM-DD). */
export function todayInSeoul(): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date());
}

/** 한국 시간 기준 현재 시각(YYYY-MM-DDTHH:mm). */
export function nowInSeoul(): string {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Seoul",
    dateStyle: "short",
    timeStyle: "short",
  })
    .format(new Date())
    .replace(" ", "T");
}

function parts(raw: string) {
  const trimmed = raw.trim();
  const [y, m, d] = trimmed.slice(0, 10).split("-").map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] ?? "";
  const maybeTime = trimmed.length >= 16 ? trimmed.slice(11, 16) : "";
  const time = /^\d{2}:\d{2}$/.test(maybeTime) ? maybeTime : "";
  return { y, m, d, weekday, time };
}

export function dayDiff(from: string, to: string): number {
  return Math.round((Date.parse(to.slice(0, 10)) - Date.parse(from.slice(0, 10))) / 86_400_000);
}

export function weekdayOf(raw: string): string {
  return parts(raw).weekday;
}

/** 한국 시간 기준으로 아직 시작 시각 전인지 판별한다. 시각이 없으면 그날 00:00으로 본다. */
export function isBeforeStart(starts: string | null | undefined, now = nowInSeoul()): boolean {
  if (!starts) return false;
  const trimmed = starts.trim();
  if (trimmed.length < 10) return false;
  const start = trimmed.length === 10 ? `${trimmed}T00:00` : trimmed.slice(0, 16).replace(" ", "T");
  return start > now;
}

/** 시작 시각(HH:mm). 비어 있거나 00:00이면 빈 글자를 돌려준다. */
export function meaningfulStartTime(raw: string | null | undefined): string {
  if (!raw) return "";
  const { time } = parts(raw);
  return time && time !== "00:00" ? time : "";
}

/** 끝 시각(HH:mm). 비어 있거나 00:00·23:59이면 빈 글자를 돌려준다. */
export function meaningfulEndTime(raw: string | null | undefined): string {
  if (!raw) return "";
  const { time } = parts(raw);
  return time && time !== "00:00" && time !== "23:59" ? time : "";
}

/** 같은 날 안에서 시작 시각이 끝 시각보다 앞서면 하루짜리 창이다. 끝 시각을 모르면 시작만 있어도 된다. */
export function isSameDayWindow(starts: string | null | undefined, ends: string): boolean {
  if (!starts || !ends) return false;
  const startDay = starts.trim().slice(0, 10);
  const endDay = ends.trim().slice(0, 10);
  const from = meaningfulStartTime(starts);
  const to = meaningfulEndTime(ends);
  return startDay === endDay && Boolean(from) && (!to || from < to);
}

/**
 * 남은 날 글자. 끝나는 때까지만 센다: `오늘 14:00`, `내일 15:00`, `D-2`, 지났으면 `마감`.
 * 오늘과 내일에는 끝 시각이 있으면 붙인다. 바로 옆에 날짜와 시각을 적는 자리(상세)는 `time: false`로 날만 쓴다.
 */
export function dueLabel(
  endsAt: string | null | undefined,
  now = nowInSeoul(),
  options: { time?: boolean } = {},
): string {
  const trimmed = (endsAt ?? "").trim();
  if (!/^\d{4}-\d{2}-\d{2}/.test(trimmed)) return "";
  const { dday, isClosed } = deadlineStatus(trimmed, now);
  if (isClosed) return "마감";
  if (dday > 1) return `D-${dday}`;
  const day = dday === 1 ? "내일" : "오늘";
  const clock = options.time === false ? "" : meaningfulEndTime(trimmed);
  return clock ? `${day} ${clock}` : day;
}

export function isUrgent(dday: number | null, isClosed: boolean): boolean {
  return !isClosed && dday !== null && dday >= 0 && dday <= 3;
}

/** 1월 4일 */
export function formatDay(raw: string): string {
  const { m, d } = parts(raw);
  return `${m}월 ${d}일`;
}

/** 올린 날. 26.12.14 */
export function formatPosted(raw: string): string {
  return raw.slice(2, 10).replaceAll("-", ".");
}

/** 12.27 (일) 15:00 */
function formatDateLabel(raw: string, time = ""): string {
  const { m, d, weekday } = parts(raw);
  return `${m}.${d} (${weekday})${time ? ` ${time}` : ""}`;
}

function formatTimeRange(startTime: string, endTime: string): string {
  return `${startTime}~${endTime}`;
}

export interface FormatDueOptions {
  /** 행사는 열린 뒤에도 창 모양을 유지하고 앞에 ~를 붙이지 않는다. */
  event?: boolean;
  /** 상세·일정 목록처럼 자리가 있을 때 아직 안 열린 여러 날 기간의 시작 시각도 보인다. */
  showStartTime?: boolean;
  /** 기준 시각(YYYY-MM-DDTHH:mm). 비우면 서울 현재 시각을 쓴다. */
  now?: string;
}

/**
 * 마감·일정 날짜 문자열.
 * - 하루짜리 창: `2.18 (목) 10:00~15:00` (신청 마감은 열린 뒤 `~2.18 (목) 15:00`, 행사는 늘 창 모양)
 * - 여러 날: `2.10 ~ 2.26 (금)` (showStartTime이고 아직 안 열렸으며 시작 시각이 있으면 `2.24 (수) 10:00 ~ 2.26 (금) 15:00`)
 * - 끝 시각 00:00·23:59와 시작 시각 00:00은 적지 않는다.
 */
export function formatDue(
  starts: string | null | undefined,
  ends: string,
  options: FormatDueOptions = {},
): string {
  const { event = false, showStartTime = false, now = nowInSeoul() } = options;
  const endTime = meaningfulEndTime(ends);
  const endDate = formatDateLabel(ends, endTime);
  const startDay = starts ? starts.trim().slice(0, 10) : "";
  const endDay = ends.trim().slice(0, 10);

  if (!startDay || startDay === endDay) {
    if (isSameDayWindow(starts, ends) && (event || isBeforeStart(starts, now))) {
      const startTime = meaningfulStartTime(starts);
      return formatDateLabel(ends, formatTimeRange(startTime, endTime));
    }
    return event ? endDate : `~${endDate}`;
  }

  const startTime = meaningfulStartTime(starts);
  if (showStartTime && startTime && isBeforeStart(starts, now)) {
    return `${formatDateLabel(starts!, startTime)} ~ ${endDate}`;
  }
  return `${formatShortDate(starts!)} ~ ${endDate}`;
}

/**
 * 카드와 공유 설명이 함께 쓰는 마감 글자. 서버의 `deadline_text.due_text`와 같은 표를 지킨다.
 * 열리기 전에는 여는 때를 앞세우고(`2.10 ~ 2.26 (금)`, `2.18 (목) 10:00~15:00`), 열린 뒤에는 끝만 쓴다(`~2.26 (금)`).
 */
export function dueText(
  starts: string | null | undefined,
  ends: string,
  now = nowInSeoul(),
): string {
  return formatDue(isBeforeStart(starts, now) ? starts : null, ends, { now });
}

/** 가이드의 카드와 단계가 쓰는 말로 된 시각. `18시`, `17시 30분`. 좁은 자리는 `17:30`. 뜻 없는 시각이면 빈 글자다. */
export function clockWords(hhmm: string, compact = false): string {
  const [hour, minute] = hhmm.split(":").map(Number);
  if (!hhmm || Number.isNaN(hour) || Number.isNaN(minute)) return "";
  if (minute === 0) return `${hour}시`;
  return compact ? `${hour}:${String(minute).padStart(2, "0")}` : `${hour}시 ${minute}분`;
}

/** 좁은 카드 칸의 짧은 마감(`~2.18`). 아직 안 열린 하루짜리 창이면 `2.18 10:00`처럼 시작을 앞세운다. */
export function formatCompactDue(
  starts: string | null | undefined,
  ends: string,
  options: { event?: boolean; now?: string } = {},
): string {
  const { event = false, now = nowInSeoul() } = options;
  if (isSameDayWindow(starts, ends) && (event || isBeforeStart(starts, now))) {
    return `${formatShortDate(ends)} ${meaningfulStartTime(starts)}`;
  }
  return event ? formatShortDate(ends) : `~${formatShortDate(ends)}`;
}

/** 날짜 묶음·일정 메모의 시각 글자. 창이면 `10:00~15:00`, 아니면 `15:00`(+suffix). */
export function formatDueTime(
  starts: string | null | undefined,
  ends: string,
  options: { suffix?: string; event?: boolean; now?: string } = {},
): string {
  const { suffix = "", event = false, now = nowInSeoul() } = options;
  const endTime = meaningfulEndTime(ends);
  if (isSameDayWindow(starts, ends) && (event || isBeforeStart(starts, now))) {
    return formatTimeRange(meaningfulStartTime(starts), endTime);
  }
  return endTime ? `${endTime}${suffix}` : "";
}

/** 날짜를 왼쪽에 크게 두는 일정 줄의 글자 */
export interface DueColumn {
  /** `2.18`. 끝나는 날만 알거나 이미 열린 기간이면 `~2.26` */
  day: string;
  weekday: string;
  /** 아직 안 열린 여러 날 기간의 끝. `~2.26 금` */
  until: string;
  /** `10:00~15:00`, `매일 10:00~15:00`, `15:00까지`. 뜻 있는 시각이 없으면 빈 글자다. */
  time: string;
}

/** 신청 마감 하나를 날짜 칸과 시각으로 나눈다. `daily`는 원문이 날마다 여닫는다고 적었을 때다. */
export function dueColumn(
  starts: string | null | undefined,
  ends: string,
  options: { daily?: boolean; now?: string } = {},
): DueColumn {
  const { daily = false, now = nowInSeoul() } = options;
  const from = meaningfulStartTime(starts);
  const to = meaningfulEndTime(ends);
  const startDay = starts ? starts.trim().slice(0, 10) : "";
  const oneDay = startDay === ends.trim().slice(0, 10);
  const ahead = Boolean(startDay) && !oneDay && isBeforeStart(starts, now);
  const shown = ahead ? starts! : ends;

  let time = to ? `${to}까지` : "";
  if (isSameDayWindow(starts, ends)) time = to ? formatTimeRange(from, to) : `${from}부터`;
  else if (daily && from && to) time = `매일 ${formatTimeRange(from, to)}`;
  else if (ahead && from) {
    time = to
      ? `${formatShortDate(starts!)} ${from} ~ ${formatShortDate(ends)} ${to}`
      : `${from}부터`;
  }
  return {
    day: `${ahead || oneDay ? "" : "~"}${formatShortDate(shown)}`,
    weekday: weekdayOf(shown),
    until: ahead ? `~${formatShortDate(ends)} ${weekdayOf(ends)}` : "",
    time,
  };
}

/** 학사일정. 하루면 1.4 (월), 여러 날이면 1.4 ~ 1.8 (금) */
export function formatSpan(starts: string, ends: string): string {
  return formatDue(starts, ends, { event: true });
}

/** 마감 하나의 남은 날과 지났는지. 시각이 없으면 그날 23:59까지로 본다. 남은 날을 세는 곳은 여기 하나다. */
export function deadlineStatus(ends: string, now = nowInSeoul()): { dday: number; isClosed: boolean } {
  const trimmed = ends.trim();
  const end = trimmed.length === 10 ? `${trimmed}T23:59` : trimmed.slice(0, 16).replace(" ", "T");
  return { dday: dayDiff(now, trimmed), isClosed: end < now };
}

/** 12.27 */
export function formatShortDate(raw: string): string {
  const { m, d } = parts(raw);
  return `${m}.${d}`;
}

/** 2025.3.24 (includeTime이면 시각이 있을 때 2025.3.24 17:00) */
export function formatDotDate(raw: string, includeTime = false): string {
  if (!raw) return "";
  const { y, m, d } = parts(raw);
  if (!y || !m || !d) return raw;
  const time = includeTime ? meaningfulEndTime(raw) : "";
  return `${y}.${m}.${d}${time ? ` ${time}` : ""}`;
}

/** 식단 코너의 운영 상태 */
export function mealStatusLabel(status: string): string {
  return { open: "운영중", upcoming: "열기 전", ended: "끝남" }[status] ?? "예정";
}
