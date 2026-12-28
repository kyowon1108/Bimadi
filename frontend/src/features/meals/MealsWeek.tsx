"use client";

import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { api } from "@/shared/api/client";
import { todayInSeoul } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { MealsMobile, MealsMobileSkeleton } from "./MealsMobile";
import {
  buildMealGrid,
  buildWeekDays,
  defaultMealDate,
  fallbackWeekRange,
  hasNoticeInGrid,
  ISO_DATE_RE,
  resolveMealRows,
  shortLocationName,
} from "./mealsModel";
import { MealsTable, MealsTableSkeleton } from "./MealsTable";

const WEEK_ARROW =
  "pressable inline-flex h-[44px] w-[44px] shrink-0 items-center justify-center rounded-full text-fg-neutral-muted hover:bg-layer-fill hover:text-fg-neutral disabled:pointer-events-none disabled:opacity-30";
const DESKTOP_BACK_BUTTON =
  "-ml-2.5 hidden h-11 w-11 shrink-0 items-center justify-center rounded-[8px] text-fg-neutral hover:bg-layer-fill-pressed md:inline-flex";
const HEADER_ROW =
  "flex min-h-11 shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1";
const TITLE_META_WRAP = "min-w-0 md:flex md:flex-wrap md:items-baseline md:gap-x-2";

function MealsWeekSkeleton({ onBack }: { onBack?: () => void }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 lg:gap-4">
      <div className={HEADER_ROW}>
        <div className="flex min-w-0 flex-1 items-center gap-1">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              aria-label="뒤로가기"
              className={DESKTOP_BACK_BUTTON}
            >
              <CaretLeft size={24} aria-hidden />
            </button>
          )}
          <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <h1 className="sr-only text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral md:not-sr-only">
              학식
            </h1>
            <SkeletonGroup
              label="식단 불러오는 중"
              className="min-w-0 md:flex md:flex-wrap md:items-center md:gap-x-2"
            >
              <div className="flex h-[22px] items-center md:h-[27px]">
                <Skeleton className="h-4 w-32 md:h-6 md:w-44" />
              </div>
              <div className="flex h-[18px] items-center">
                <Skeleton className="h-3.5 w-28" />
              </div>
            </SkeletonGroup>
          </div>
        </div>
        <div className="-mr-2.5 flex shrink-0 items-center gap-0.5">
          <button type="button" disabled aria-label="이전 주" className={WEEK_ARROW}>
            <CaretLeft size={20} aria-hidden />
          </button>
          <button type="button" disabled aria-label="다음 주" className={WEEK_ARROW}>
            <CaretRight size={20} aria-hidden />
          </button>
        </div>
      </div>
      <MealsMobileSkeleton />
      <MealsTableSkeleton />
    </div>
  );
}

function MealsWeekInner({ onBack }: { onBack?: () => void }) {
  const pathname = usePathname() || "/meals/";
  const params = useSearchParams();
  const router = useRouter();
  const rawWeekParam = params.get("week") ?? "";
  const weekParam = ISO_DATE_RE.test(rawWeekParam) ? rawWeekParam : "";

  const meals = useQuery({
    queryKey: ["meals", weekParam],
    queryFn: () => api.getMeals(weekParam),
    placeholderData: (previous) => previous,
  });

  const [selectedDate, setSelectedDate] = useState<string>("");
  const [pendingWeek, setPendingWeek] = useState<string | null>(null);

  const today = meals.data?.today || todayInSeoul();
  const activeWeek = meals.data?.week || weekParam;
  const thisWeek = meals.data?.this_week || "";
  const prev = meals.data?.prev || "";
  const next = meals.data?.next || "";
  const notice = meals.data?.notice?.trim() || "";
  const isThisWeek = !thisWeek || !activeWeek || activeWeek === thisWeek;

  useEffect(() => {
    setSelectedDate("");
  }, [activeWeek]);

  useEffect(() => {
    if (!pendingWeek) return;
    const targetMatchesUrl =
      weekParam === pendingWeek ||
      (weekParam === "" && Boolean(thisWeek) && pendingWeek === thisWeek);
    if (
      meals.data?.week === pendingWeek ||
      meals.isError ||
      (targetMatchesUrl && !meals.isFetching && !meals.isPlaceholderData)
    ) {
      setPendingWeek(null);
    }
  }, [
    meals.data?.week,
    meals.isError,
    meals.isFetching,
    meals.isPlaceholderData,
    pendingWeek,
    thisWeek,
    weekParam,
  ]);

  const switching =
    (meals.isPlaceholderData && meals.isFetching) ||
    (pendingWeek !== null && meals.data?.week !== pendingWeek);

  const setWeek = (targetWeek: string) => {
    if (switching) return;
    if (targetWeek && targetWeek !== meals.data?.week) {
      setPendingWeek(targetWeek);
    }
    const sp = new URLSearchParams(params.toString());
    if (!targetWeek || (thisWeek && targetWeek === thisWeek)) {
      sp.delete("week");
    } else {
      sp.set("week", targetWeek);
    }
    const qs = sp.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  const weekDays = useMemo(
    () => buildWeekDays(meals.data, activeWeek, today),
    [activeWeek, meals.data, today],
  );
  const rows = useMemo(() => resolveMealRows(meals.data, weekDays), [meals.data, weekDays]);
  const grid = useMemo(() => buildMealGrid(rows, weekDays), [rows, weekDays]);
  const defaultDate = useMemo(() => defaultMealDate(weekDays, today), [today, weekDays]);

  const activeDay = useMemo(() => {
    if (selectedDate) {
      const picked = weekDays.find((d) => d.date === selectedDate);
      if (picked) return picked;
    }
    return weekDays.find((d) => d.date === defaultDate) ?? weekDays[0] ?? null;
  }, [defaultDate, selectedDate, weekDays]);

  if (meals.isPending) {
    return <MealsWeekSkeleton onBack={onBack} />;
  }

  if (meals.isError && !meals.data) {
    return (
      <div className="flex min-h-0 flex-1 flex-col gap-4">
        <div className="sr-only md:not-sr-only md:flex md:min-h-11 md:items-center md:gap-1">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              aria-label="뒤로가기"
              className={DESKTOP_BACK_BUTTON}
            >
              <CaretLeft size={24} aria-hidden />
            </button>
          )}
          <h1 className="text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral">
            학식
          </h1>
        </div>
        <StateMessage
          kind="error"
          title="식단을 불러오지 못했어요"
          className="min-h-[calc(100dvh-220px-var(--safe-bottom))] justify-center pb-16 pt-6"
          action={
            <button type="button" className={STATE_BUTTON} onClick={() => meals.refetch()}>
              다시 시도
            </button>
          }
        />
      </div>
    );
  }

  const weekLabel = meals.data?.label || fallbackWeekRange(weekDays);
  const weekRange = meals.data?.range || (meals.data?.label ? fallbackWeekRange(weekDays) : "");
  const location = shortLocationName(meals.data?.location ?? "");
  const metaParts = [weekRange, location].filter(Boolean);

  const showTopNotice = Boolean(notice) && grid.length > 0 && !hasNoticeInGrid(notice, grid);

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 lg:gap-4">
      <div className={HEADER_ROW}>
        <div className="flex min-w-0 flex-1 items-center gap-1">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              aria-label="뒤로가기"
              className={DESKTOP_BACK_BUTTON}
            >
              <CaretLeft size={24} aria-hidden />
            </button>
          )}
          <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <h1 className="sr-only text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral md:not-sr-only">
              학식
            </h1>
            <div className={TITLE_META_WRAP}>
              {weekLabel && (
                <h2 className="text-[16px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral md:text-[20px]">
                  {weekLabel}
                </h2>
              )}
              {metaParts.length > 0 && (
                <p className="relative truncate text-[13px] font-normal leading-[1.4] text-fg-neutral-muted tnum">
                  <MetaLine parts={metaParts} oneLine />
                </p>
              )}
            </div>
          </div>
        </div>

        <div className="-mr-2.5 flex shrink-0 items-center gap-0.5">
          {!isThisWeek && thisWeek && (
            <button
              type="button"
              aria-disabled={switching || undefined}
              onClick={() => !switching && setWeek(thisWeek)}
              className={`pressable inline-flex h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-[8px] px-2.5 text-[13px] font-semibold text-fg-neutral-muted hover:bg-layer-fill hover:text-fg-neutral md:text-[15px] ${
                switching ? "opacity-50" : ""
              }`}
            >
              이번 주
            </button>
          )}
          <button
            type="button"
            disabled={!prev}
            aria-disabled={switching || !prev}
            onClick={() => prev && !switching && setWeek(prev)}
            aria-label="이전 주"
            className={`${WEEK_ARROW} ${switching ? "opacity-50" : ""}`}
          >
            <CaretLeft size={20} aria-hidden />
          </button>
          <button
            type="button"
            disabled={!next}
            aria-disabled={switching || !next}
            onClick={() => next && !switching && setWeek(next)}
            aria-label="다음 주"
            className={`${WEEK_ARROW} ${switching ? "opacity-50" : ""}`}
          >
            <CaretRight size={20} aria-hidden />
          </button>
        </div>
      </div>

      {showTopNotice && (
        <p className="shrink-0 border-t border-stroke-neutral-muted pt-2.5 text-[13px] font-normal leading-[1.45] text-fg-neutral-muted">
          {notice}
        </p>
      )}

      <div
        className={`flex min-h-0 flex-1 flex-col transition-opacity duration-200 ease-out motion-reduce:transition-none ${
          switching ? "opacity-60" : "opacity-100"
        }`}
      >
        <MealsMobile
          weekDays={weekDays}
          grid={grid}
          activeDay={activeDay}
          today={today}
          notice={notice}
          onSelectDate={setSelectedDate}
        />
        <MealsTable
          weekLabel={weekLabel}
          weekDays={weekDays}
          grid={grid}
          today={today}
          notice={notice}
        />
      </div>
    </div>
  );
}

/** 주간 학식. AppShell 안의 남은 높이를 채운다. */
export function MealsWeek({ onBack }: { onBack?: () => void }) {
  return (
    <Suspense fallback={<MealsWeekSkeleton onBack={onBack} />}>
      <MealsWeekInner onBack={onBack} />
    </Suspense>
  );
}
