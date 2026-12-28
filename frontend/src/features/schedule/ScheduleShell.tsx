"use client";

import { useEffect, useState } from "react";
import { STATE_BUTTON } from "@/features/notices/StateMessage";
import { todayInSeoul } from "@/shared/lib/format";
import { StaticTextTabs } from "@/shared/ui/Skeleton";
import type { TextTab } from "@/shared/ui/TextTabs";
import type { ScheduleTab } from "./agendaData";
import { parseIsoDate, toIsoDate } from "./lanes";
import { MonthCalendarSkeleton } from "./MonthCalendarSkeleton";
import { ScheduleStreamSkeleton } from "./ScheduleStream";

export const NARROW_TABS: readonly TextTab<ScheduleTab>[] = [
  { id: "saved", label: "목록" },
  { id: "calendar", label: "달력" },
];

export const DESKTOP_HEADER_LINK =
  "pressable inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[8px] px-2.5 text-[15px] font-semibold text-fg-neutral-muted hover:text-fg-neutral";
export const SCHEDULE_GRID =
  "grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_420px] xl:items-start xl:gap-8 [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:flex-1 [@media(min-width:1280px)_and_(min-height:700px)]:items-stretch";
export const CALENDAR_COL =
  "min-w-0 xl:sticky xl:top-6 xl:self-start [@media(min-width:1280px)_and_(min-height:700px)]:static [@media(min-width:1280px)_and_(min-height:700px)]:flex [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:flex-col [@media(min-width:1280px)_and_(min-height:700px)]:self-stretch";
export const AGENDA_COL =
  "flex min-w-0 flex-col gap-3 [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:overflow-hidden";
/** `relative`가 없으면 안의 `sr-only`가 목록에 잘리지 않고 문서를 늘려, 내용 뒤로 빈 화면이 스크롤된다. */
export const AGENDA_SECTION =
  "relative min-w-0 rounded-[8px] focus-visible:-outline-offset-2 [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0 [@media(min-width:1280px)_and_(min-height:700px)]:flex-1 [@media(min-width:1280px)_and_(min-height:700px)]:overflow-y-auto [@media(min-width:1280px)_and_(min-height:700px)]:pr-2.5";

function msUntilSeoulMidnight(): number {
  const { year, monthIndex, day } = parseIsoDate(todayInSeoul());
  const nextDay = toIsoDate(year, monthIndex, day + 1);
  return Math.max(1000, Date.parse(`${nextDay}T00:00:00+09:00`) - Date.now() + 250);
}

/** 한국 시간 기준 오늘을 자정과 화면 복귀 때 새로 잡는다. */
export function useTodayInSeoul(): string {
  const [today, setToday] = useState(todayInSeoul);

  useEffect(() => {
    let timer = 0;
    const sync = () => {
      const next = todayInSeoul();
      setToday((prev) => (prev === next ? prev : next));
    };
    const schedule = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        sync();
        schedule();
      }, msUntilSeoulMidnight());
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        sync();
        schedule();
      }
    };
    const onFocus = () => {
      sync();
      schedule();
    };
    sync();
    schedule();
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("focus", onFocus);
    };
  }, []);

  return today;
}

/** 데스크톱에서 달력의 달을 넘기면 오른쪽 목록을 그 달 위치로 스크롤한다. */
export function scrollStreamToMonth(
  container: HTMLElement | null,
  monthKey: string,
  today: string,
  toTopIfCurrent = false,
) {
  if (!container || typeof window === "undefined") return;
  if (!window.matchMedia("(min-width: 1280px)").matches) return;
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const behavior: ScrollBehavior = reduced ? "auto" : "smooth";
  const isInner =
    container.scrollHeight > container.clientHeight + 1 &&
    getComputedStyle(container).overflowY !== "visible";

  if (toTopIfCurrent && monthKey === today.slice(0, 7)) {
    if (isInner) container.scrollTo({ top: 0, behavior });
    else window.scrollTo({ top: 0, behavior });
    return;
  }

  const sections = Array.from(container.querySelectorAll<HTMLElement>("[data-schedule-month]"));
  if (sections.length === 0) return;
  const target =
    sections.find((el) => (el.dataset.scheduleMonth ?? "") >= monthKey) ??
    (monthKey <= today.slice(0, 7) ? sections[0] : sections.at(-1));
  if (!target) return;

  if (isInner) {
    const top =
      target.getBoundingClientRect().top -
      container.getBoundingClientRect().top +
      container.scrollTop;
    container.scrollTo({ top: Math.max(0, top), behavior });
  } else {
    target.scrollIntoView({ block: "start", behavior });
  }
}

export function ScheduleGridSkeleton() {
  return (
    <div className={SCHEDULE_GRID}>
      <div className="xl:hidden">
        <StaticTextTabs tabs={NARROW_TABS} value="saved" label="일정 보기" />
      </div>
      <div className="xl:hidden">
        <ScheduleStreamSkeleton />
      </div>
      <div className={`${CALENDAR_COL} hidden xl:block`}>
        <MonthCalendarSkeleton />
      </div>
      <div className={`${AGENDA_COL} hidden xl:flex`}>
        <section aria-label="일정 목록" className={AGENDA_SECTION}>
          <ScheduleStreamSkeleton />
        </section>
      </div>
    </div>
  );
}

export function PartialErrorBanner({
  message,
  retrying,
  onRetry,
}: {
  message: string;
  retrying: boolean;
  onRetry: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-stroke-neutral-muted pb-3"
    >
      <p className="text-[15px] font-semibold text-fg-neutral">{message}</p>
      <button
        type="button"
        aria-disabled={retrying || undefined}
        className={`${STATE_BUTTON} shrink-0 aria-disabled:opacity-50`}
        onClick={onRetry}
      >
        다시 시도
      </button>
    </div>
  );
}
