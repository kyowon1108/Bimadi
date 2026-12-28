"use client";

import type { DailyMenu } from "@/shared/api/types";
import { formatDay, mealStatusLabel } from "@/shared/lib/format";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { type MealGridRow, MON_TO_FRI, shortWeekday } from "./mealsModel";

const SKELETON_TABLE_COLS =
  "grid grid-cols-[144px_repeat(5,minmax(0,1fr))] xl:grid-cols-[164px_repeat(5,minmax(0,1fr))]";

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

/** 1024px 이상 데스크톱 표: 세로선·상자 없이 가로선으로만 나눈다. */
export function MealsTable({
  weekLabel,
  weekDays,
  grid,
  today,
  notice,
}: {
  weekLabel: string;
  weekDays: DailyMenu[];
  grid: MealGridRow[];
  today: string;
  notice: string;
}) {
  return (
    <div className="relative hidden border-t border-stroke-neutral-muted lg:block lg:min-h-0 lg:flex-1 lg:overflow-y-auto">
      <table className="w-full table-fixed border-collapse">
        <caption className="sr-only">{weekLabel ? `${weekLabel} 학식 식단표` : "주간 학식 식단표"}</caption>
        <colgroup>
          <col className="w-[144px] xl:w-[164px]" />
          {weekDays.map((day) => (
            <col key={day.date} />
          ))}
        </colgroup>

        <thead>
          <tr className="border-b border-stroke-neutral-muted">
            <th scope="col" className="py-3 pl-0 pr-4 text-start text-[13px] font-semibold text-fg-neutral-subtle">
              <span className="sr-only">끼니</span>
            </th>
            {weekDays.map((day) => {
              const isToday = day.date === today;
              const wk = shortWeekday(day.date, day.weekday);
              const dayNumber = Number(day.date.slice(8, 10));
              const hasMeals = day.corners.length > 0;

              return (
                <th
                  key={day.date}
                  scope="col"
                  aria-current={isToday ? "date" : undefined}
                  aria-label={`${formatDay(day.date)} ${wk}요일${isToday ? ", 오늘" : ""}`}
                  className="px-3 py-2.5 text-start align-middle last:pr-0 xl:px-4 xl:py-3"
                >
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`text-[15px] font-bold leading-[1.3] ${
                        isToday || hasMeals ? "text-fg-neutral" : "text-fg-neutral-subtle"
                      }`}
                    >
                      {wk}
                    </span>
                    <span
                      className={
                        isToday
                          ? "inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-fg-neutral px-1.5 text-[13px] font-bold text-layer-basement tnum"
                          : `text-[13px] font-semibold tnum ${hasMeals ? "text-fg-neutral-muted" : "text-fg-neutral-subtle"}`
                      }
                    >
                      {dayNumber}
                    </span>
                  </div>
                </th>
              );
            })}
          </tr>
        </thead>

        <tbody className="divide-y divide-stroke-neutral-muted border-b border-stroke-neutral-muted">
          {grid.length === 0 ? (
            <tr>
              <th
                scope="row"
                className="py-6 pl-0 pr-4 text-start align-middle text-[15px] font-bold text-fg-neutral-subtle"
              >
                학식
              </th>
              <td
                colSpan={weekDays.length}
                className="px-3 py-10 text-center align-middle text-[15px] font-normal text-fg-neutral-subtle"
              >
                {notice || "식단 없음"}
              </td>
            </tr>
          ) : (
            grid.map(({ row, cells, wholeWeekClosedReason }) => (
              <tr key={row.name}>
                <th
                  scope="row"
                  className="py-4 pl-0 pr-4 text-start align-top font-normal xl:py-5"
                >
                  <div className="flex flex-col gap-1">
                    <span className="break-keep text-[15px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral">
                      {row.name}
                    </span>
                    {row.time && (
                      <span className="text-[13px] leading-[1.35] text-fg-neutral-muted tnum">
                        {row.time}
                      </span>
                    )}
                    {row.price && (
                      <span className="pt-0.5 leading-[1.35]">
                        <PriceText raw={row.price} />
                      </span>
                    )}
                  </div>
                </th>

                {wholeWeekClosedReason ? (
                  <td
                    colSpan={weekDays.length}
                    className="px-3 py-6 text-center align-middle text-[15px] font-normal leading-[1.5] text-fg-neutral-muted break-keep"
                  >
                    {wholeWeekClosedReason}
                  </td>
                ) : (
                  cells.map((cell) => {
                    const isToday = cell.date === today;
                    const isOpenNow = isToday && cell.corner?.status === "open";

                    return (
                      <td
                        key={cell.date}
                        className="px-3 py-4 align-top last:pr-0 xl:px-4 xl:py-5"
                      >
                        {cell.corner ? (
                          <div className="flex flex-col gap-1.5">
                            {isOpenNow && (
                              <span className="text-[13px] font-bold leading-[1.3] text-fg-neutral">
                                {mealStatusLabel(cell.corner.status)}
                              </span>
                            )}
                            <ul className="flex flex-col gap-1 text-[13px] leading-[1.45] text-fg-neutral xl:text-[15px] xl:leading-[1.45]">
                              {cell.corner.items.map((dish, idx) => (
                                <li key={`${dish}-${idx}`} className="break-keep [overflow-wrap:anywhere]">
                                  {dish}
                                </li>
                              ))}
                            </ul>
                          </div>
                        ) : cell.closedReason ? (
                          <p className="break-keep text-[13px] leading-[1.5] text-fg-neutral-muted [overflow-wrap:anywhere]">
                            {cell.closedReason}
                          </p>
                        ) : (
                          <p className="text-[13px] leading-[1.5] text-fg-neutral-subtle">식단 없음</p>
                        )}
                      </td>
                    );
                  })
                )}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}

export function MealsTableSkeleton() {
  return (
    <div className="hidden border-t border-stroke-neutral-muted lg:block">
      <div className={`${SKELETON_TABLE_COLS} border-b border-stroke-neutral-muted`}>
        <div className="py-2.5 pl-0 pr-4 xl:py-3" />
        {MON_TO_FRI.map((wk) => (
          <div key={wk} className="px-3 py-2.5 last:pr-0 xl:px-4 xl:py-3">
            <div className="flex h-6 items-center gap-1.5">
              <span className="text-[15px] font-bold leading-[1.3] text-fg-neutral-subtle">{wk}</span>
              <SkeletonGroup>
                <Skeleton className="h-3.5 w-5" />
              </SkeletonGroup>
            </div>
          </div>
        ))}
      </div>
      <SkeletonGroup>
        {[0, 1].map((rowIdx) => (
          <div
            key={rowIdx}
            className={`${SKELETON_TABLE_COLS} border-b border-stroke-neutral-muted`}
          >
            <div className="flex flex-col gap-1 py-4 pl-0 pr-4 xl:py-5">
              <div className="flex h-[20px] items-center">
                <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
              </div>
              <div className="flex h-[18px] items-center">
                <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
              </div>
              <div className="flex h-[20px] items-center pt-0.5">
                <Skeleton className={`h-4 ${SKELETON_W.short}`} />
              </div>
            </div>
            {MON_TO_FRI.map((wk) => (
              <div key={wk} className="flex flex-col gap-1 px-3 py-4 last:pr-0 xl:px-4 xl:py-5">
                <div className="flex h-[19px] items-center xl:h-[22px]">
                  <Skeleton className={`h-3.5 xl:h-4 ${SKELETON_W.long}`} />
                </div>
                <div className="flex h-[19px] items-center xl:h-[22px]">
                  <Skeleton className={`h-3.5 xl:h-4 ${SKELETON_W.mid}`} />
                </div>
                <div className="flex h-[19px] items-center xl:h-[22px]">
                  <Skeleton className={`h-3.5 xl:h-4 ${SKELETON_W.mid}`} />
                </div>
                <div className="flex h-[19px] items-center xl:h-[22px]">
                  <Skeleton className={`h-3.5 xl:h-4 ${SKELETON_W.short}`} />
                </div>
              </div>
            ))}
          </div>
        ))}
      </SkeletonGroup>
    </div>
  );
}
