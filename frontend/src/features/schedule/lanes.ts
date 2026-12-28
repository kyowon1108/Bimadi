import type { GuideRef } from "@/shared/api/types";
import { formatShortDate } from "@/shared/lib/format";

export interface CalendarSavedItem {
  kind: "saved";
  id: string;
  noticeId: string;
  /** 막대 시작일 "YYYY-MM-DD" */
  start: string;
  /** 마감일 "YYYY-MM-DD" */
  end: string;
  /** 정렬용 전체 시각 문자열 */
  endsAt: string;
  /** 막대에 표시할 짧은 이름 */
  label: string;
  /** title 속성에 넣을 전체 이름 */
  fullTitle: string;
  applied: boolean;
}

export interface CalendarAcademicItem {
  kind: "academic";
  id: string;
  /** "YYYY-MM-DD" */
  start: string;
  /** "YYYY-MM-DD" */
  end: string;
  title: string;
  /** 여러 날 기간이면 "~1.12", 하루면 "" */
  endShort: string;
  guide?: GuideRef | null;
}

export const WEEKDAY_NAMES = ["일", "월", "화", "수", "목", "금", "토"] as const;

const DAY_MS = 86_400_000;

/** Date.UTC만을 사용해 YYYY-MM-DD 문자열을 만든다. */
export function toIsoDate(year: number, monthIndex: number, day: number): string {
  return new Date(Date.UTC(year, monthIndex, day)).toISOString().slice(0, 10);
}

export function parseIsoDate(iso: string): { year: number; monthIndex: number; day: number; utcMs: number } {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const utcMs = Date.UTC(y, m - 1, d);
  return { year: y, monthIndex: m - 1, day: d, utcMs };
}

/** ISO 날짜를 지정한 일수만큼 옮긴다. */
export function shiftIsoDate(iso: string, deltaDays: number): string {
  const { year, monthIndex, day } = parseIsoDate(iso);
  return toIsoDate(year, monthIndex, day + deltaDays);
}

/** 시작일부터 종료일까지의 일수(양 끝 포함). */
export function daySpanCount(start: string, end: string): number {
  const a = parseIsoDate(start).utcMs;
  const b = parseIsoDate(end).utcMs;
  return Math.max(1, Math.round((b - a) / DAY_MS) + 1);
}

/**
 * 월 달력 배열(그 달에 필요한 4~6주).
 * 폰과 데스크톱 모두 첫 주와 마지막 주의 앞뒤 달 날짜를 실제 ISO 날짜로 채운다.
 */
export function buildMonthWeeks(year: number, monthIndex: number): string[][] {
  const firstWeekday = new Date(Date.UTC(year, monthIndex, 1)).getUTCDay();
  const daysInMonth = new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate();
  const weekCount = Math.ceil((firstWeekday + daysInMonth) / 7);
  return Array.from({ length: weekCount }, (_, weekIdx) =>
    Array.from({ length: 7 }, (_, dayIdx) =>
      toIsoDate(year, monthIndex, weekIdx * 7 + dayIdx - firstWeekday + 1),
    ),
  );
}

/** "2월 18일 목요일" 형식의 날짜 문자열을 만든다. 기준 연도와 다르면 연도를 붙인다. */
export function formatKoreanMonthDayWeekday(iso: string, referenceYear?: number): string {
  const { year, monthIndex, day, utcMs } = parseIsoDate(iso);
  const weekday = WEEKDAY_NAMES[new Date(utcMs).getUTCDay()];
  const yearPrefix = referenceYear !== undefined && year !== referenceYear ? `${year}년 ` : "";
  return `${yearPrefix}${monthIndex + 1}월 ${day}일 ${weekday}요일`;
}

/** "2월 17일 (수)" 형식의 시트 제목 문자열을 만든다. */
export function formatDaySheetTitle(iso: string): string {
  const { monthIndex, day, utcMs } = parseIsoDate(iso);
  const weekday = WEEKDAY_NAMES[new Date(utcMs).getUTCDay()];
  return `${monthIndex + 1}월 ${day}일 (${weekday})`;
}

/**
 * 나와 상관없는 학사일정은 달력과 목록에서 뺀다. 교수회의는 누구에게나,
 * 재학 중이면 복학신청, 2학년부터는 신입생 일정이다. 내 정보를 고르지 않았으면 다 보인다.
 */
export function isHiddenAcademicEvent(
  title: string,
  me?: { enrollment?: string; grade?: number } | null,
): boolean {
  if (title.includes("교수회의")) return true;
  if (me?.enrollment === "enrolled" && /복학\s*신청/.test(title)) return true;
  const notFreshman =
    me?.enrollment === "enrolled" || me?.enrollment === "leave" || (me?.grade ?? 0) >= 2;
  if (!notFreshman || /재학/.test(title)) return false;
  return (
    /신입생|신\s*[·ㆍ,/]\s*편입생|새내기/.test(title) ||
    (/입학식/.test(title) && !/개강/.test(title))
  );
}

/** 수업일수·개교기념일·법정 공휴일처럼 학생이 따로 할 일이 없는 날은 목록에서 빼고 달력에는 둔다. */
export function isListExcludedAcademicEvent(title: string): boolean {
  return /수업\s*일수|개교\s*기념일|(?:임시|지정)\s*휴업일|대체\s*(?:공)?휴일|임시\s*공휴일|삼일절|현충일|광복절|개천절|한글날|어린이날|부처님\s*오신\s*날|석가\s*탄신일|성탄절|설날|추석|신정/.test(
    title,
  );
}

/**
 * 학사일정 이름에서 연도(2027학년도 등)와 학기(1학기, 2학기)를 빼고 대괄호를 벗긴다.
 * 뺀 뒤 뜻이 없어지면 원래 이름을 그대로 돌려준다.
 */
export function formatAcademicTitle(title: string): string {
  const original = title.trim();
  if (!original) return "";
  const cleaned = original
    .replace(/20\d{2}\s*-\s*[12]학기/g, " ")
    .replace(/20\d{2}\s*학년도/g, " ")
    .replace(/(?<![0-9])[12]학기/g, " ")
    .replace(/\[([^\]]*)\]/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  const meaningful = cleaned.replace(/[\s·•\-_/()[\],.!?~]/g, "");
  if (meaningful.length < 2 || /^(?:기간|일정|안내)$/.test(meaningful)) {
    return original;
  }
  return cleaned;
}

function stripNoticePrefix(rawTitle: string): string {
  let text = rawTitle.trim();
  let prev = "";
  while (text && text !== prev) {
    prev = text;
    text = text
      .replace(/^\[[^\]]+\]\s*/, "")
      .replace(/^20\d{2}-[12]학기\s*/, "")
      .replace(/^20\d{2}\s*(?:학년도|년도|년|(?=\s))\s*/, "")
      .replace(/^[12]학기\s*/, "")
      .trim();
  }
  return text || rawTitle.trim();
}

/** `[현대자동차그룹 자율주행챌린지 2027] 참가자 모집`처럼 앞을 떼면 무엇인지 알 수 없는 제목인가. */
const HOLLOW_TITLE =
  /^(?:참가자?|참여자?|지원자|대상자|서포터즈|학생|신입생|신규|추가|온라인|\s|\d+(?:기|차))*(?:모집|선발|신청|접수|안내|공고|\s)+$/;

/**
 * 찜한 마감 막대 이름. 공지 이름에서 앞의 [부서], 연도, 학기와 끝의 `안내`, `공고`를 뗀다.
 * 마감 이름(`1차 신청`, `2~4학년`)은 막대만 보고는 무엇인지 알 수 없어 쓰지 않는다. 날짜를 누르면 나온다.
 */
export function formatSavedPillLabel(noticeTitle: string): string {
  const name = stripNoticePrefix(noticeTitle);
  const brackets = /^(?:\[[^\]]+\]\s*)+/.exec(noticeTitle.trim())?.[0].match(/[^[\]]+(?=\])/g);
  const whole = brackets && HOLLOW_TITLE.test(name) ? `${brackets[brackets.length - 1].trim()} ${name}` : name;
  return whole.replace(/(?:\s*(?:안내|공고|알림))+$/, "") || whole;
}

/** 학사일정 기간 끝 날 표기("~1.12"). 하루 일정이면 빈 글자. */
export function formatAcademicEndShort(start: string, end: string): string {
  const normalizedEnd = end >= start ? end : start;
  return normalizedEnd > start ? `~${formatShortDate(normalizedEnd)}` : "";
}
