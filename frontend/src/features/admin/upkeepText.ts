import { formatShortDate, weekdayOf } from "@/shared/lib/format";
import type { Upkeep, UpkeepItem } from "./adminApi";

export const UPKEEP_KINDS: Record<UpkeepItem["kind"], string> = {
  answer: "답변 기한",
  newer: "새 공고 미반영",
  rule: "규정 개정 미반영",
  task: "할 일",
  busy: "배포 금지",
};

export interface UpkeepGroups {
  now: UpkeepItem[];
  week: UpkeepItem[];
  later: UpkeepItem[];
}

/** 이번 주 일요일. 날짜 글자끼리 견준다 */
function sundayOf(today: string): string {
  const day = new Date(`${today}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + ((7 - day.getUTCDay()) % 7));
  return day.toISOString().slice(0, 10);
}

/** 날이 없거나 오늘까지 온 것, 일요일까지인 것, 나머지. 오늘 배포를 막는 날은 화면 맨 위에 따로 있어 뺀다. */
export function groupUpkeep({ today, items, deploy_blocked }: Upkeep): UpkeepGroups {
  const sunday = sundayOf(today);
  const kept = items.filter((i) => !(deploy_blocked && i.kind === "busy" && i.day === today));
  return {
    now: kept.filter((i) => i.day <= today),
    week: kept.filter((i) => i.day > today && i.day <= sunday),
    later: kept.filter((i) => i.day > sunday),
  };
}

/** 아직 손대야 하는 것. 몰리는 날은 할 일이 아니다. */
export const isOpen = (item: UpkeepItem): boolean => !item.done_at && item.kind !== "busy";

export const upkeepDay = (raw: string) => `${formatShortDate(raw)} (${weekdayOf(raw)})`;

/** 12.30 (수). 여러 날 걸리는 할 일은 12.31 ~ 1.8 (금), 시작한 뒤에는 ~1.8 (금) */
export function upkeepDate({ day: from, until }: UpkeepItem, today: string): string {
  if (!from) return "";
  if (!until || until === from) return upkeepDay(from);
  return from <= today ? `~${upkeepDay(until)}` : `${formatShortDate(from)} ~ ${upkeepDay(until)}`;
}
