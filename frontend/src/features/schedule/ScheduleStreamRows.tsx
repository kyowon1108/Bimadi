"use client";

import { memo } from "react";
import { type RowActions, TaskRow } from "@/features/term/TaskRow";
import { formatDue } from "@/shared/lib/format";
import type { AcademicItem } from "./agendaData";
import {
  type CalendarAcademicItem,
  formatAcademicEndShort,
  formatAcademicTitle,
  formatKoreanMonthDayWeekday,
  parseIsoDate,
} from "./lanes";
import type { ScheduleDayGroup } from "./scheduleStream";

export function toCalendarAcademicItem(
  item: AcademicItem,
  keyPrefix: string,
): CalendarAcademicItem {
  const end = item.end >= item.start ? item.end : item.start;
  return {
    kind: "academic",
    id: `${keyPrefix}-${item.start}-${end}-${item.title}`,
    start: item.start,
    end,
    title: formatAcademicTitle(item.title),
    endShort: formatAcademicEndShort(item.start, end),
    guide: item.guide ?? null,
  };
}

/** 학사일정 한 줄. 그림 없이 옅은 글자 한 줄과 오른쪽 마감(`~2.12 (금)`)만 둔다. */
export const AcademicRow = memo(function AcademicRow({
  item,
  keyPrefix,
  ongoing = false,
  expanded = false,
  onOpen,
}: {
  item: AcademicItem;
  keyPrefix: string;
  ongoing?: boolean;
  expanded?: boolean;
  onOpen: (item: AcademicItem, anchorEl: HTMLElement, keyPrefix: string) => void;
}) {
  const end = item.end >= item.start ? item.end : item.start;
  const title = formatAcademicTitle(item.title);
  const endLabel = ongoing || end > item.start ? formatDue(null, end) : "";

  return (
    <button
      type="button"
      title={endLabel ? `${title} ${endLabel}` : title}
      aria-expanded={expanded}
      onClick={(e) => onOpen(item, e.currentTarget, keyPrefix)}
      className="flex min-h-11 w-full cursor-pointer items-baseline justify-between gap-3 border-t border-stroke-neutral-muted py-3 text-left transition-colors first:border-t-0 hover:text-fg-neutral"
    >
      <span className="min-w-0 break-keep text-[15px] font-normal leading-[1.4] tracking-[-0.02em] text-fg-neutral-muted [overflow-wrap:anywhere]">
        {title}
      </span>
      {endLabel && (
        <span className="shrink-0 text-[13px] leading-[1.45] text-fg-neutral-muted tnum">
          {endLabel}
        </span>
      )}
    </button>
  );
});

export const StreamDayRow = memo(function StreamDayRow({
  group,
  today,
  todayYear,
  actions,
  expandedAcademicId,
  onOpenAcademic,
}: {
  group: ScheduleDayGroup;
  today: string;
  todayYear: number;
  actions: RowActions;
  expandedAcademicId: string | null;
  onOpenAcademic: (item: AcademicItem, anchorEl: HTMLElement, keyPrefix: string) => void;
}) {
  const { day: dayNum } = parseIsoDate(group.day);
  const isToday = group.day === today;

  return (
    <div
      data-agenda-day={group.day}
      role="group"
      aria-label={formatKoreanMonthDayWeekday(group.day, todayYear)}
      className="flex items-start gap-3"
    >
      <div aria-hidden className="w-[32px] shrink-0 pt-3.5 text-left">
        <span
          className={`block text-[20px] font-bold leading-[1.2] tracking-[-0.025em] tnum ${
            isToday ? "text-fg-neutral" : "text-fg-neutral-muted"
          }`}
        >
          {dayNum}
        </span>
      </div>
      <div className="min-w-0 flex-1">
        {group.items.map((entry) => {
          if (entry.kind === "task") {
            return (
              <TaskRow
                key={entry.task.key}
                task={entry.task}
                actions={actions}
                variant="dated"
              />
            );
          }
          const rowId = toCalendarAcademicItem(entry.item, group.day).id;
          return (
            <AcademicRow
              key={`${entry.item.title}-${entry.item.start}-${entry.item.end}`}
              item={entry.item}
              keyPrefix={group.day}
              expanded={expandedAcademicId === rowId}
              onOpen={onOpenAcademic}
            />
          );
        })}
      </div>
    </div>
  );
});
