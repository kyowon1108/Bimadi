"use client";

import { useCallback, useEffect, useState } from "react";
import { StateMessage } from "@/features/notices/StateMessage";
import { Fold } from "@/features/term/Fold";
import { type RowActions, STREAM_THUMB, TaskRow } from "@/features/term/TaskRow";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { AcademicEventPopover, AcademicEventSheet } from "./AcademicEventPopover";
import type { AcademicItem } from "./agendaData";
import type { CalendarAcademicItem } from "./lanes";
import { AcademicRow, StreamDayRow, toCalendarAcademicItem } from "./ScheduleStreamRows";
import type { ScheduleStreamData } from "./scheduleStream";

/** 내 일정, 학사일정, 예정 공지, 완료를 한 줄기로 그리는 목록. */
export function ScheduleStream({
  stream,
  today,
  actions,
}: {
  stream: ScheduleStreamData;
  today: string;
  actions: RowActions;
}) {
  const todayYear = Number(today.slice(0, 4));
  const [popoverAcademic, setPopoverAcademic] = useState<{
    event: CalendarAcademicItem;
    anchorEl: HTMLElement;
  } | null>(null);
  const [sheetAcademic, setSheetAcademic] = useState<CalendarAcademicItem | null>(null);

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 768px)");
    const onChange = (e: MediaQueryListEvent) => {
      if (e.matches) setSheetAcademic(null);
      else setPopoverAcademic(null);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const closePopoverAcademic = useCallback(() => setPopoverAcademic(null), []);
  const closeSheetAcademic = useCallback(() => setSheetAcademic(null), []);

  const openAcademic = useCallback(
    (item: AcademicItem, anchorEl: HTMLElement, keyPrefix: string) => {
      const calItem = toCalendarAcademicItem(item, keyPrefix);
      if (window.matchMedia("(min-width: 768px)").matches) {
        setPopoverAcademic((prev) =>
          prev && prev.event.id === calItem.id ? null : { event: calItem, anchorEl },
        );
      } else {
        setSheetAcademic(calItem);
      }
    },
    [],
  );

  if (stream.isEmpty) {
    return <StateMessage kind="empty" title="일정이 없어요" />;
  }

  const expandedAcademicId = popoverAcademic?.event.id ?? null;

  return (
    <>
      <div className="flex flex-col gap-6 pb-2">
        {stream.needsAnswer.length > 0 && (
          <section aria-label="확인 필요" className="flex flex-col">
            <div className="py-2">
              <h2 className="text-[15px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral">
                확인 필요
              </h2>
            </div>
            <div className="border-t border-stroke-neutral-muted">
              {stream.needsAnswer.map((task) => (
                <TaskRow
                  key={task.key}
                  task={task}
                  actions={actions}
                  variant="needs_answer"
                />
              ))}
            </div>
          </section>
        )}

        {stream.ongoing.length > 0 && (
          <section aria-label="진행 중" className="flex flex-col">
            <div className="sticky top-14 z-10 bg-layer-basement py-2 md:top-0">
              <h2 className="text-[13px] font-semibold leading-[1.35] tracking-[-0.015em] text-fg-neutral-muted">
                진행 중
              </h2>
            </div>
            <div className="border-t border-stroke-neutral-muted">
              {stream.ongoing.map((item) => {
                const rowId = toCalendarAcademicItem(item, "ongoing").id;
                return (
                  <AcademicRow
                    key={`ongoing-${item.title}-${item.start}-${item.end}`}
                    item={item}
                    keyPrefix="ongoing"
                    ongoing
                    expanded={expandedAcademicId === rowId}
                    onOpen={openAcademic}
                  />
                );
              })}
            </div>
          </section>
        )}

        {stream.months.map((month) => (
          <section
            key={month.monthKey}
            data-schedule-month={month.monthKey}
            aria-label={month.label}
            className="flex flex-col"
          >
            <div className="sticky top-14 z-10 bg-layer-basement py-2 md:top-0">
              <h2 className="text-[15px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral tnum">
                {month.label}
              </h2>
            </div>
            <div className="divide-y divide-stroke-neutral-muted border-t border-stroke-neutral-muted">
              {month.days.map((group) => {
                const dayExpandedId =
                  expandedAcademicId && expandedAcademicId.startsWith(`${group.day}-`)
                    ? expandedAcademicId
                    : null;
                return (
                  <StreamDayRow
                    key={group.day}
                    group={group}
                    today={today}
                    todayYear={todayYear}
                    actions={actions}
                    expandedAcademicId={dayExpandedId}
                    onOpenAcademic={openAcademic}
                  />
                );
              })}
            </div>
          </section>
        ))}

        {stream.upcoming.length > 0 && (
          <section aria-label={`예정 공지 ${stream.upcoming.length}`} className="flex flex-col">
            <div className="py-2">
              <h2 className="text-[15px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral tnum">
                예정 공지{" "}
                <span className="font-semibold text-fg-neutral-muted">
                  {stream.upcoming.length}
                </span>
              </h2>
            </div>
            <div className="border-t border-stroke-neutral-muted">
              {stream.upcoming.map((task) => (
                <TaskRow
                  key={task.key}
                  task={task}
                  actions={actions}
                  variant="upcoming"
                />
              ))}
            </div>
          </section>
        )}

        {stream.finished.length > 0 && (
          <div className="border-t border-stroke-neutral-muted pt-1">
            <Fold title="완료" count={stream.finished.length}>
              <div className="border-t border-stroke-neutral-muted">
                {stream.finished.map((task) => (
                  <TaskRow
                    key={task.key}
                    task={task}
                    actions={actions}
                    variant="finished"
                  />
                ))}
              </div>
            </Fold>
          </div>
        )}
      </div>

      {popoverAcademic && (
        <AcademicEventPopover
          event={popoverAcademic.event}
          anchorEl={popoverAcademic.anchorEl}
          onClose={closePopoverAcademic}
        />
      )}

      <AcademicEventSheet event={sheetAcademic} onClose={closeSheetAcademic} />
    </>
  );
}

export function ScheduleStreamSkeleton() {
  return (
    <SkeletonGroup label="일정 불러오는 중" className="flex flex-col gap-6 pb-2">
      {[0, 1].map((section) => (
        <div key={section} className="flex flex-col">
          <div className="py-2">
            <Skeleton className="h-5 w-24" />
          </div>
          <div className="divide-y divide-stroke-neutral-muted border-t border-stroke-neutral-muted">
            {[0, 1].map((row) => (
              <div key={row} className="flex items-start gap-3">
                <div className="w-[32px] shrink-0 pt-3.5">
                  <Skeleton className="h-6 w-6" />
                </div>
                <div className="flex min-h-[68px] min-w-0 flex-1 items-center gap-3 py-3">
                  <Skeleton className={`${STREAM_THUMB} shrink-0 rounded-[8px]`} />
                  <div className="flex min-w-0 flex-1 flex-col gap-2">
                    <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
                    <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </SkeletonGroup>
  );
}
