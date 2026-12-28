"use client";

import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import type { CSSProperties } from "react";
import { Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { WEEKDAY_NAMES } from "./lanes";

export const CALENDAR_SECTION =
  "flex flex-col [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:flex-1";
export const CALENDAR_HEADER =
  "mb-3 flex shrink-0 items-center justify-between gap-2 md:border-b md:border-stroke-neutral-muted";
export const CALENDAR_BODY =
  "flex flex-col [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:flex-1";
export const WEEKDAY_ROW =
  "grid shrink-0 grid-cols-7 py-2 text-center text-[0.75rem] font-normal leading-4 text-fg-neutral-subtle md:text-[0.8125rem]";
export const PHONE_WEEK =
  "relative min-h-[max(5rem,calc((100dvh-22rem)/var(--weeks)))] border-t border-stroke-neutral-muted pb-[0.375rem]";
export const DESKTOP_GRID =
  "no-scrollbar hidden md:block [@media(min-width:1280px)_and_(min-height:700px)]:grid [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:flex-1 [@media(min-width:1280px)_and_(min-height:700px)]:grid-rows-[repeat(var(--weeks),minmax(min-content,1fr))] [@media(min-width:1280px)_and_(min-height:700px)]:overflow-y-auto";
export const DESKTOP_WEEK =
  "relative flex min-h-[7rem] flex-col border-t border-stroke-neutral-muted pb-[0.375rem] [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0";
export const MONTH_ARROW =
  "pressable inline-flex h-[44px] w-[44px] shrink-0 items-center justify-center rounded-full text-fg-neutral-muted hover:bg-layer-fill hover:text-fg-neutral";

export const weeksStyle = (count: number) => ({ "--weeks": count }) as CSSProperties;

const SKELETON_COLS = [0, 1, 2, 3, 4, 5, 6];
const SKELETON_BAR_WEEKS: readonly { colStart: number; colEnd: number; lane: number }[][] = [
  [
    { colStart: 1, colEnd: 6, lane: 1 },
    { colStart: 2, colEnd: 8, lane: 2 },
  ],
  [
    { colStart: 1, colEnd: 5, lane: 1 },
    { colStart: 5, colEnd: 8, lane: 1 },
    { colStart: 2, colEnd: 7, lane: 2 },
    { colStart: 1, colEnd: 4, lane: 3 },
  ],
  [
    { colStart: 1, colEnd: 6, lane: 1 },
    { colStart: 3, colEnd: 8, lane: 2 },
  ],
  [
    { colStart: 2, colEnd: 5, lane: 1 },
    { colStart: 1, colEnd: 7, lane: 2 },
  ],
  [{ colStart: 3, colEnd: 6, lane: 1 }],
];

export function CalendarGridSkeleton() {
  return (
    <>
      <SkeletonGroup className="md:hidden" style={weeksStyle(5)}>
        {SKELETON_BAR_WEEKS.map((bars, weekIdx) => (
          <div key={weekIdx} className={PHONE_WEEK}>
            <div className="grid h-[1.875rem] grid-cols-7 items-center">
              {SKELETON_COLS.map((colIdx) => (
                <span key={colIdx} className="flex justify-center">
                  <Skeleton className="h-[1.25rem] w-[1.25rem] !rounded-full" />
                </span>
              ))}
            </div>
            <div className="grid grid-cols-7 auto-rows-[1.25rem] gap-y-[0.1875rem]">
              {bars.map((bar, idx) => (
                <div
                  key={idx}
                  style={{
                    gridColumn: `${bar.colStart} / ${bar.colEnd}`,
                    gridRow: `${bar.lane}`,
                  }}
                  className="px-0.5"
                >
                  <Skeleton className="h-full w-full !rounded-[4px]" />
                </div>
              ))}
            </div>
          </div>
        ))}
      </SkeletonGroup>

      <SkeletonGroup className={DESKTOP_GRID} style={weeksStyle(5)}>
        {SKELETON_BAR_WEEKS.map((bars, weekIdx) => (
          <div key={weekIdx} className={DESKTOP_WEEK}>
            <div className="grid grid-cols-7">
              {SKELETON_COLS.map((colIdx) => (
                <div key={colIdx} className="flex justify-center pt-1.5 pb-1">
                  <Skeleton className="h-[1.75rem] w-[1.75rem] !rounded-full" />
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 auto-rows-[1.375rem] gap-y-[0.1875rem]">
              {bars.map((bar, idx) => (
                <div
                  key={idx}
                  style={{
                    gridColumn: `${bar.colStart} / ${bar.colEnd}`,
                    gridRow: `${bar.lane}`,
                  }}
                  className="px-0.5"
                >
                  <Skeleton className="h-full w-full !rounded-[4px]" />
                </div>
              ))}
            </div>
          </div>
        ))}
      </SkeletonGroup>
    </>
  );
}

/** 빌드 때 오늘 날짜가 박히지 않도록 요일, 화살표 틀은 진짜로 두고 주별 막대 자리만 채운다. */
export function MonthCalendarSkeleton() {
  return (
    <section aria-label="달력" className={CALENDAR_SECTION}>
      <div className={CALENDAR_HEADER}>
        <div className="flex min-h-11 w-full items-center justify-between gap-2">
          <SkeletonGroup>
            <Skeleton className="h-6 w-28" />
          </SkeletonGroup>
          <div className="-mr-2.5 flex items-center gap-0.5">
            <button
              type="button"
              disabled
              aria-label="이전 달"
              className={`${MONTH_ARROW} disabled:pointer-events-none disabled:opacity-40`}
            >
              <CaretLeft size={20} aria-hidden />
            </button>
            <button
              type="button"
              disabled
              aria-label="다음 달"
              className={`${MONTH_ARROW} disabled:pointer-events-none disabled:opacity-40`}
            >
              <CaretRight size={20} aria-hidden />
            </button>
          </div>
        </div>
      </div>

      <div className={CALENDAR_BODY}>
        <div aria-hidden className={WEEKDAY_ROW}>
          {WEEKDAY_NAMES.map((weekday, i) => (
            <span key={weekday} className={i === 0 ? "text-fg-critical" : undefined}>
              {weekday}
            </span>
          ))}
        </div>

        <CalendarGridSkeleton />
      </div>
    </section>
  );
}
