"use client";

import { type KeyboardEvent, useRef } from "react";
import type { DailyMenu } from "@/shared/api/types";
import { formatDay, mealStatusLabel } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { type MealGridRow, MON_TO_FRI, shortWeekday } from "./mealsModel";

const WEEK_STRIP = "grid grid-cols-5 border-b border-stroke-neutral-muted";
const DAY_BUTTON =
  "-mb-px flex min-h-[48px] min-w-0 flex-col items-center justify-center gap-0.5 border-b-2 py-1.5 text-center transition-colors";
/** 메뉴가 5개 이상이면 두 열로 나눠 390×844에서 스크롤 없이 들어오게 한다. */
const TWO_COL_THRESHOLD = 5;

function PriceText({ raw }: { raw: string }) {
  const match = raw.trim().match(/^([\d,]+)\s*(원)$/);
  if (!match) return <span className="text-[13px] font-semibold text-fg-neutral tnum">{raw}</span>;
  return (
    <span className="tnum">
      <span className="text-[15px] font-semibold text-fg-neutral">{match[1]}</span>
      <span className="ml-0.5 text-[13px] font-normal text-fg-neutral-muted">{match[2]}</span>
    </span>
  );
}

/** 1024px 미만(폰·태블릿): 위에 요일 밑줄 줄, 아래에 선으로 나눈 끼니별 식단. */
export function MealsMobile({
  weekDays,
  grid,
  activeDay,
  today,
  notice,
  onSelectDate,
}: {
  weekDays: DailyMenu[];
  grid: MealGridRow[];
  activeDay: DailyMenu | null;
  today: string;
  notice: string;
  onSelectDate: (date: string) => void;
}) {
  const buttonRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const activeDayIndex = activeDay ? weekDays.findIndex((d) => d.date === activeDay.date) : 0;

  const onDayKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const last = weekDays.length - 1;
    let nextIndex: number | undefined;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      nextIndex = index === last ? 0 : index + 1;
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      nextIndex = index === 0 ? last : index - 1;
    } else if (e.key === "Home") {
      nextIndex = 0;
    } else if (e.key === "End") {
      nextIndex = last;
    }
    if (nextIndex === undefined) return;
    e.preventDefault();
    buttonRefs.current[nextIndex]?.focus();
    onSelectDate(weekDays[nextIndex].date);
  };

  return (
    <div className="flex flex-col lg:hidden">
      <div role="radiogroup" aria-label="요일" className={WEEK_STRIP}>
        {weekDays.map((day, idx) => {
          const hasMeals = day.corners.length > 0;
          const active = activeDay?.date === day.date;
          const isToday = day.date === today;
          const wk = shortWeekday(day.date, day.weekday);
          const dayNumber = Number(day.date.slice(8, 10));

          return (
            <button
              key={day.date}
              ref={(el) => {
                buttonRefs.current[idx] = el;
              }}
              type="button"
              role="radio"
              aria-checked={active}
              aria-current={isToday ? "date" : undefined}
              aria-label={`${formatDay(day.date)} ${wk}요일${isToday ? ", 오늘" : ""}${!hasMeals ? ", 식단 없음" : ""}`}
              tabIndex={active ? 0 : -1}
              onClick={() => onSelectDate(day.date)}
              onKeyDown={(e) => onDayKeyDown(e, idx)}
              className={`${DAY_BUTTON} ${
                active
                  ? "border-fg-neutral text-fg-neutral"
                  : "border-transparent text-fg-neutral-subtle hover:text-fg-neutral"
              }`}
            >
              <span
                className={`text-[13px] leading-4 ${
                  active || isToday
                    ? "font-semibold text-fg-neutral"
                    : hasMeals
                      ? "font-normal text-fg-neutral-muted"
                      : "font-normal text-fg-neutral-subtle"
                }`}
              >
                {wk}
              </span>
              <span
                className={
                  isToday
                    ? "inline-flex h-[24px] w-[24px] items-center justify-center rounded-full bg-fg-neutral text-[13px] font-bold leading-none text-layer-basement tnum"
                    : `inline-flex h-[24px] items-center justify-center text-[15px] leading-none tnum ${
                        active
                          ? "font-bold text-fg-neutral"
                          : hasMeals
                            ? "font-semibold text-fg-neutral"
                            : "font-normal text-fg-neutral-subtle"
                      }`
                }
              >
                {dayNumber}
              </span>
            </button>
          );
        })}
      </div>

      {grid.length === 0 ? (
        <div className="flex min-h-[120px] items-center justify-center py-6 text-center">
          <p className="text-[15px] font-normal text-fg-neutral-subtle">{notice || "식단 없음"}</p>
        </div>
      ) : (
        <div className="divide-y divide-stroke-neutral-muted">
          {grid.map(({ row, cells, wholeWeekClosedReason }) => {
            const cell = cells[activeDayIndex >= 0 ? activeDayIndex : 0];
            const corner = cell?.corner ?? null;
            const closedReason = cell?.closedReason || wholeWeekClosedReason;
            const isToday = activeDay?.date === today;
            const isOpenNow = isToday && corner?.status === "open";
            const items = corner?.items ?? [];
            const twoCols = items.length >= TWO_COL_THRESHOLD;
            const displayTime = corner?.operating_time || row.time;
            const displayPrice = corner?.price || row.price;

            return (
              <section key={row.name} aria-label={row.name} className="flex flex-col gap-2 py-3">
                <div className="flex items-baseline justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <h3 className="text-[15px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral">
                      {row.name}
                    </h3>
                    {(isOpenNow || displayTime) && (
                      <p className="mt-0.5 text-[13px] leading-[1.35] text-fg-neutral-muted tnum">
                        <MetaLine
                          parts={[
                            isOpenNow && {
                              text: mealStatusLabel(corner.status),
                              tone: "font-semibold text-fg-neutral",
                            },
                            displayTime,
                          ]}
                        />
                      </p>
                    )}
                  </div>
                  {displayPrice && (
                    <div className="shrink-0">
                      <PriceText raw={displayPrice} />
                    </div>
                  )}
                </div>

                {items.length > 0 ? (
                  <ul
                    className={
                      twoCols
                        ? "grid grid-cols-2 gap-x-4 gap-y-0.5 text-[15px] leading-[1.4] text-fg-neutral"
                        : "flex flex-col gap-0.5 text-[15px] leading-[1.4] text-fg-neutral"
                    }
                  >
                    {items.map((dish, idx) => (
                      <li key={`${dish}-${idx}`} className="min-w-0 break-keep [overflow-wrap:anywhere]">
                        {dish}
                      </li>
                    ))}
                  </ul>
                ) : closedReason ? (
                  <p className="break-keep text-[15px] leading-[1.4] text-fg-neutral-muted [overflow-wrap:anywhere]">
                    {closedReason}
                  </p>
                ) : (
                  <p className="text-[15px] leading-[1.4] text-fg-neutral-subtle">식단 없음</p>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function MealsMobileSkeleton() {
  return (
    <div className="flex flex-col lg:hidden">
      <div aria-hidden className={WEEK_STRIP}>
        {MON_TO_FRI.map((wk) => (
          <div key={wk} className={`${DAY_BUTTON} border-transparent text-fg-neutral-subtle`}>
            <span className="text-[13px] font-normal leading-4 text-fg-neutral-subtle">{wk}</span>
            <SkeletonGroup className="inline-flex h-[24px] items-center justify-center">
              <Skeleton className="h-4 w-5" />
            </SkeletonGroup>
          </div>
        ))}
      </div>
      <SkeletonGroup className="divide-y divide-stroke-neutral-muted">
        {[0, 1].map((idx) => (
          <div key={idx} className="flex flex-col gap-2 py-3">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <div className="flex h-[20px] w-48 items-center">
                  <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
                </div>
                <div className="mt-0.5 flex h-[18px] w-48 items-center">
                  <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
                </div>
              </div>
              <div className="flex h-[20px] shrink-0 items-center">
                <Skeleton className="h-4 w-14" />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-x-4 gap-y-0.5">
              <div className="flex h-[21px] items-center">
                <Skeleton className={`h-4 ${SKELETON_W.long}`} />
              </div>
              <div className="flex h-[21px] items-center">
                <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
              </div>
              <div className="flex h-[21px] items-center">
                <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
              </div>
              <div className="flex h-[21px] items-center">
                <Skeleton className={`h-4 ${SKELETON_W.short}`} />
              </div>
            </div>
          </div>
        ))}
      </SkeletonGroup>
    </div>
  );
}
