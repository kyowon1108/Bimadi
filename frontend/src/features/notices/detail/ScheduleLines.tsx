"use client";

import { deadlineStatus, dueColumn, isUrgent } from "@/shared/lib/format";
import type { ScheduleLine } from "../scheduleGroups";

export const SCHEDULE_GROUP_TITLE =
  "break-keep text-[13px] font-semibold leading-[20px] text-fg-neutral-muted";

/** 묶음 사이의 자리. 제목이 없는 묶음은 선을 그어 앞 묶음과 가른다. */
export function scheduleGroupGap(idx: number, titled: boolean): string {
  if (idx === 0) return titled ? "mt-2" : "";
  return titled ? "mt-4" : "mt-2 border-t border-stroke-neutral-weak";
}

/** 일정 한 줄의 글자. 왼쪽에 날짜, 오른쪽에 누구의 날인지와 시각. 상세와 일정 창이 함께 쓴다. */
export function ScheduleLineText<T>({
  line,
  picked = false,
}: {
  line: ScheduleLine<T>;
  picked?: boolean;
}) {
  const { deadline, closed } = line;
  const due = dueColumn(deadline.starts_at, deadline.ends_at, { daily: line.daily });
  const urgent = isUrgent(deadlineStatus(deadline.ends_at).dday, closed);
  const main = closed ? "text-fg-neutral-muted" : picked ? "text-fg-brand" : "text-fg-neutral";
  // 사흘 안에 끝나는 날만 빨강이다. 아직 안 열린 기간이면 끝나는 날은 아랫줄에 있다
  const day = urgent && !due.until ? "text-fg-critical" : main;
  return (
    <span className="flex min-w-0 flex-1 items-start gap-3">
      <span className="w-[76px] shrink-0 whitespace-nowrap tnum">
        <span className={`text-[16px] font-bold leading-[22px] ${day}`}>{due.day}</span>{" "}
        <span className="text-[13px] font-normal leading-[22px] text-fg-neutral-muted">
          {due.weekday}
        </span>
        {due.until && (
          <span
            className={`block text-[13px] leading-[19px] ${
              urgent ? "font-bold text-fg-critical" : "font-normal text-fg-neutral-muted"
            }`}
          >
            {due.until}
          </span>
        )}
      </span>
      <span className="min-w-0 flex-1 break-keep [overflow-wrap:anywhere]">
        <span
          className={`block text-[15px] leading-[22px] ${picked ? "font-bold" : "font-medium"} ${main}`}
        >
          {line.name}
        </span>
        {[line.detail, due.time].filter(Boolean).map((text) => (
          <span
            key={text}
            className="block text-[13px] font-normal leading-[19px] text-fg-neutral-muted tnum"
          >
            {text}
          </span>
        ))}
      </span>
    </span>
  );
}
