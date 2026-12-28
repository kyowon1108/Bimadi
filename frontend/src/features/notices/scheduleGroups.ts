import type { DeadlineItem } from "@/shared/api/types";
import {
  isBeforeStart,
  meaningfulEndTime,
  meaningfulStartTime,
  nowInSeoul,
} from "@/shared/lib/format";
import { deadlineName, plainName } from "./noticeFacts";

/** 일정 한 줄. 이름에 적힌 말만 자리를 나눠 담는다. */
export interface ScheduleLine<T> {
  item: T;
  deadline: DeadlineItem;
  /** 굵게 보이는 말. 묶음 안이면 누구의 날인지, 아니면 마감의 이름 그대로 */
  name: string;
  /** 이름 아래에 옅게 붙는 말 */
  detail: string;
  /** 묶음 안에서 일의 이름만 뺀 말 그대로. 묶지 않은 줄은 빈 글자다. */
  whose: string;
  /** 원문이 `매일 10~15시`라고 적은 기간 */
  daily: boolean;
  closed: boolean;
}

export interface ScheduleGroup<T> {
  /** 같은 일의 이름. 묶지 않은 줄들은 빈 글자다. */
  title: string;
  lines: ScheduleLine<T>[];
}

const TAIL_BRACKET = /\s*\(([^()]*)\)$/;
const HOURS = /^(매일\s*)?(\d{1,2})(?::(\d{2}))?\s*시?\s*[~∼-]\s*(\d{1,2})(?::(\d{2}))?\s*시?$/;
/** 무엇을 하는지 혼자서는 알 수 없는 끝말. 앞 낱말까지 있어야 일의 이름이 된다. */
const BARE_ACT = /^(신청|접수|지원|모집|제출|납부|등록|정정|변경|취소|신고|확인|이수|기간|마감)$/;
/** 사람이나 과목을 가리키는 끝말. 앞부분이 누구의 날인지 읽힐 때만 묶는다. */
const WHOSE = /(학년|[가-힣]생|[가-힣]자|대학|대|학과|학부|공과|과목)$/;
const COLLEGE_THEN_GRADE = /^(.*(?:대학|대|학과|학부|공과))\s+((?:\d\s*[~,]\s*)?\d학년(?:\s*\([^()]*\))?)$/;
const TURN = /^\d+(일차|차|회차)$/;

interface Parsed {
  /** 시각 괄호를 뺀 이름 */
  name: string;
  daily: boolean;
  /** 견줄 때 쓰는 일의 이름. 띄어쓰기를 없앴다. */
  key: string;
  task: string;
  whose: string;
  tail: string;
}

function sameTime(hour: string, minute: string | undefined, time: string): boolean {
  return `${hour.padStart(2, "0")}:${minute ?? "00"}` === time;
}

/** 이름 끝의 `(매일 10~15시)`가 마감의 시각과 같으면 시각 줄로 옮긴다. 다르면 이름에 그대로 둔다. */
function takeHours(label: string, deadline: DeadlineItem): { name: string; daily: boolean } {
  const words = label.match(TAIL_BRACKET)?.[1].trim().match(HOURS);
  const starts = deadline.starts_at;
  const oneDay = starts?.slice(0, 10) === deadline.ends_at.slice(0, 10);
  if (
    !words ||
    !(oneDay || words[1]) ||
    !sameTime(words[2], words[3], meaningfulStartTime(starts)) ||
    !sameTime(words[4], words[5], meaningfulEndTime(deadline.ends_at))
  ) {
    return { name: label, daily: false };
  }
  return { name: label.replace(TAIL_BRACKET, ""), daily: !oneDay };
}

function parse(deadline: DeadlineItem): Parsed {
  const { name, daily } = takeHours(plainName(deadline.label), deadline);
  const tail = name.match(TAIL_BRACKET)?.[1].trim() ?? "";
  const words = name.replace(TAIL_BRACKET, "").split(/\s+/);
  const size = BARE_ACT.test(words.at(-1) ?? "") ? 2 : 1;
  const task = words.slice(-size).join(" ");
  const whose = words.slice(0, -size).join(" ");
  const clear = words.length >= size && !/[()]/.test(task);
  return { name, daily, key: clear ? task.replace(/\s/g, "") : "", task, whose, tail };
}

function line<T>(
  item: T,
  deadline: DeadlineItem,
  parsed: Parsed,
  closed: boolean,
  grouped: boolean,
): ScheduleLine<T> {
  const base = { item, deadline, daily: parsed.daily, closed };
  if (!grouped) return { ...base, name: deadlineName(parsed.name), detail: "", whose: "" };
  // `인문대 1학년, 공대 2학년`은 앞뒤가 짝이라 나누지 않는다
  const college = parsed.whose.match(COLLEGE_THEN_GRADE);
  const split =
    (college && !college[1].includes("학년") ? college : null) ?? parsed.whose.match(/^(.+?)\s*\(([^()]*)\)$/);
  const turn = TURN.test(parsed.tail) ? ` ${parsed.tail}` : "";
  return {
    ...base,
    whose: parsed.tail ? `${parsed.whose} (${parsed.tail})` : parsed.whose,
    name: `${split?.[1] ?? parsed.whose}${turn}`,
    detail: [split?.[2] ?? "", turn ? "" : parsed.tail].filter(Boolean).join(", "),
  };
}

/** `수강신청` 묶음 곁에 혼자 있는 `수강포기 신청`은 `수강포기`를 제목으로 둔다. 앞 묶음의 줄로 읽히지 않는다. */
function siblingTitle(task: string, together: ReadonlySet<string>): string {
  const [work, act] = task.split(" ");
  const kin = [...together].some((key) => key.slice(0, 2) === work.slice(0, 2));
  return act && work.length > 2 && kin ? work : "";
}

/**
 * 줄의 차례. 끝나는 날, 여는 날, 끝나는 시각 순이다.
 * 이미 열린 기간은 끝나는 날만 보이므로 여는 날을 견주지 않고 맨 앞에 둔다.
 */
function orderKey({ starts_at, ends_at }: DeadlineItem, now: string): string {
  const day = ends_at.slice(0, 10);
  const opens = starts_at?.slice(0, 10) ?? "";
  const opened = opens !== day && !isBeforeStart(starts_at, now);
  return [day, opened ? "" : opens, ends_at.slice(11, 16) || "23:59"].join(" ");
}

/**
 * 마감을 같은 일(`수강신청`, `수강 정정`)끼리 묶는다. 끝나는 차례이고 지난 것은 뒤에 둔다.
 * 일의 이름이 글자로 같고, 앞부분이 누구의 날인지 읽히고, 사이에 다른 일이 끼지 않을 때만 묶는다.
 * 하나라도 어긋나면 그 일은 묶지 않고 이름을 그대로 둔다.
 */
export function groupSchedule<T>(
  items: readonly T[],
  deadlineOf: (item: T) => DeadlineItem,
  isClosed: (item: T) => boolean = () => false,
  now = nowInSeoul(),
): ScheduleGroup<T>[] {
  const rows = items
    .map((item) => {
      const deadline = deadlineOf(item);
      return { item, deadline, parsed: parse(deadline), closed: isClosed(item) };
    })
    .sort((a, b) => orderKey(a.deadline, now).localeCompare(orderKey(b.deadline, now)));

  const places = new Map<string, number[]>();
  rows.forEach(({ parsed }, i) => {
    if (parsed.key) places.set(parsed.key, [...(places.get(parsed.key) ?? []), i]);
  });
  const together = new Set(
    [...places]
      .filter(
        ([, at]) =>
          at.length > 1 &&
          at[at.length - 1] - at[0] === at.length - 1 &&
          at.every((i) => WHOSE.test(rows[i].parsed.whose.replace(TAIL_BRACKET, ""))),
      )
      .map(([key]) => key),
  );

  const groups: ScheduleGroup<T>[] = [];
  let last = "";
  for (const { item, deadline, parsed, closed } of rows) {
    const grouped = together.has(parsed.key);
    const made = line(item, deadline, parsed, closed, grouped);
    if (grouped && parsed.key === last) {
      groups[groups.length - 1].lines.push(made);
      continue;
    }
    last = grouped ? parsed.key : "";
    const title = grouped ? parsed.task : parsed.whose ? "" : siblingTitle(parsed.task, together);
    groups.push({ title, lines: [made] });
  }

  for (const group of groups) group.lines.sort((a, b) => Number(a.closed) - Number(b.closed));
  groups.sort((a, b) => Number(a.lines[0].closed) - Number(b.lines[0].closed));

  // 이름 없는 묶음이 잇따르면 한 묶음으로 보인다
  return groups.reduce<ScheduleGroup<T>[]>((all, group) => {
    const before = all.at(-1);
    if (before && !before.title && !group.title) before.lines.push(...group.lines);
    else all.push(group);
    return all;
  }, []);
}
