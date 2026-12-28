"use client";

import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import { type KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AcademicEventPopover } from "./AcademicEventPopover";
import {
  buildBarEvents,
  buildDayAriaLabel,
  type CalendarHoliday,
  fitMonthWeekBars,
  layoutMonthWeekBars,
  MOBILE_MAX_LANES,
  splitLongAcademic,
  summarizeMonthDays,
} from "./barLanes";
import {
  buildMonthWeeks,
  type CalendarAcademicItem,
  type CalendarSavedItem,
  parseIsoDate,
  toIsoDate,
  WEEKDAY_NAMES,
} from "./lanes";
import {
  CALENDAR_BODY,
  CALENDAR_HEADER,
  CALENDAR_SECTION,
  CalendarGridSkeleton,
  DESKTOP_GRID,
  DESKTOP_WEEK,
  MONTH_ARROW,
  MonthCalendarSkeleton,
  PHONE_WEEK,
  WEEKDAY_ROW,
  weeksStyle,
} from "./MonthCalendarSkeleton";
import { PeriodLine, WeekBars } from "./WeekBars";

export { MonthCalendarSkeleton };

const FIT_MEDIA = "(min-width: 1280px) and (min-height: 700px)";
const PHONE_WRAPS_AT = 4;
const DESKTOP_WRAPS_AT = Number.POSITIVE_INFINITY;

interface MonthCalendarProps {
  year: number;
  monthIndex: number;
  today: string;
  selectedDay: string;
  openNoticeId: string | null;
  loading?: boolean;
  savedItems: CalendarSavedItem[];
  academicItems: CalendarAcademicItem[];
  marked?: { start: string; end: string } | null;
  holidays: readonly CalendarHoliday[];
  onSelectDay: (day: string) => void;
  onOpenDay?: (day: string) => void;
  onMoveMonth: (delta: number) => void;
  onGoToday?: () => void;
  onOpenNotice: (noticeId: string) => void;
  focusMobileDayRef?: { current: ((day: string) => void) | null };
}

function dayCircleClass({
  isSelected,
  isToday,
  inMonth,
  isRed,
}: {
  isSelected: boolean;
  isToday: boolean;
  inMonth: boolean;
  isRed: boolean;
}): string {
  if (isToday && isSelected) {
    return "bg-fg-neutral font-bold text-layer-basement ring-1 ring-fg-neutral ring-offset-1 ring-offset-layer-basement";
  }
  if (isToday) {
    return "bg-fg-neutral font-bold text-layer-basement";
  }
  const color = !inMonth ? "text-fg-neutral-subtle" : isRed ? "text-fg-critical" : "text-fg-neutral";
  return isSelected ? `ring-[1.5px] ring-inset ring-fg-neutral font-bold ${color}` : `font-medium ${color}`;
}

const KEY_DELTAS: Record<string, number> = {
  ArrowLeft: -1,
  ArrowRight: 1,
  ArrowUp: -7,
  ArrowDown: 7,
};

export function MonthCalendar({
  year,
  monthIndex,
  today,
  selectedDay,
  openNoticeId,
  loading = false,
  savedItems,
  academicItems,
  marked = null,
  holidays,
  onSelectDay,
  onOpenDay,
  onMoveMonth,
  onGoToday,
  onOpenNotice,
  focusMobileDayRef,
}: MonthCalendarProps) {
  const monthStart = toIsoDate(year, monthIndex, 1);
  const monthEnd = toIsoDate(year, monthIndex + 1, 0);
  const isOtherMonth = monthStart.slice(0, 7) !== today.slice(0, 7);
  const compactRefs = useRef<Map<string, HTMLButtonElement>>(new Map());
  const desktopRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const desktopGridRef = useRef<HTMLDivElement>(null);
  const pendingFocus = useRef<{ mode: "compact" | "desktop"; day: string } | null>(null);
  const [heightRem, setHeightRem] = useState<number | null>(null);

  const [openedAcademic, setOpenedAcademic] = useState<{
    event: CalendarAcademicItem;
    anchorEl: HTMLElement;
  } | null>(null);

  const weeks = useMemo(() => buildMonthWeeks(year, monthIndex), [year, monthIndex]);
  const flatDays = useMemo(() => weeks.flat(), [weeks]);

  const events = useMemo(
    () => buildBarEvents(savedItems, academicItems, holidays),
    [academicItems, holidays, savedItems],
  );
  const barEvents = useMemo(() => splitLongAcademic(events), [events]);
  const mobileLayouts = useMemo(
    () => layoutMonthWeekBars(weeks, barEvents, MOBILE_MAX_LANES, PHONE_WRAPS_AT),
    [barEvents, weeks],
  );
  const desktopLayouts = useMemo(
    () => fitMonthWeekBars(weeks, barEvents, heightRem, DESKTOP_WRAPS_AT),
    [barEvents, heightRem, weeks],
  );
  const daySummaries = useMemo(
    () => summarizeMonthDays(weeks, events, holidays),
    [events, holidays, weeks],
  );
  const isRedDay = (day: string) =>
    new Date(parseIsoDate(day).utcMs).getUTCDay() === 0 || Boolean(daySummaries.get(day)?.holiday);

  useEffect(() => {
    const grid = desktopGridRef.current;
    if (!grid) return;
    const fits = window.matchMedia(FIT_MEDIA);
    const measure = () => {
      const rem = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      setHeightRem(fits.matches && grid.clientHeight > 0 ? grid.clientHeight / rem : null);
    };
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(grid);
    fits.addEventListener("change", measure);
    return () => {
      watch.disconnect();
      fits.removeEventListener("change", measure);
    };
  }, [loading]);

  useEffect(() => {
    if (!focusMobileDayRef) return;
    focusMobileDayRef.current = (day: string) => {
      const btn = compactRefs.current.get(day);
      if (btn) {
        btn.focus({ preventScroll: true });
      } else {
        pendingFocus.current = { mode: "compact", day };
      }
    };
    return () => {
      focusMobileDayRef.current = null;
    };
  }, [focusMobileDayRef]);

  useEffect(() => {
    setOpenedAcademic(null);
  }, [year, monthIndex]);

  useEffect(() => {
    if (openNoticeId) setOpenedAcademic(null);
  }, [openNoticeId]);

  const focusableDay = useMemo(() => {
    if (flatDays.includes(selectedDay)) return selectedDay;
    if (flatDays.includes(today)) return today;
    return monthStart;
  }, [flatDays, monthStart, selectedDay, today]);

  useEffect(() => {
    const target = pendingFocus.current;
    if (!target || target.day !== selectedDay) return;
    pendingFocus.current = null;
    if (target.mode === "compact") {
      compactRefs.current.get(target.day)?.focus({ preventScroll: true });
    } else {
      const idx = flatDays.indexOf(target.day);
      desktopRefs.current[idx]?.focus({ preventScroll: true });
      desktopRefs.current[idx]?.scrollIntoView({ block: "nearest" });
    }
  }, [year, monthIndex, selectedDay, flatDays]);

  const pickDay = (day: string) => {
    onSelectDay(day);
    if ((daySummaries.get(day)?.totalCount ?? 0) > 0) onOpenDay?.(day);
  };

  const onDayKeyDown = (
    e: KeyboardEvent<HTMLButtonElement>,
    flatIndex: number,
    mode: "compact" | "desktop",
  ) => {
    const delta = KEY_DELTAS[e.key];
    if (delta === undefined) return;
    e.preventDefault();

    const nextIndex = flatIndex + delta;
    if (nextIndex >= 0 && nextIndex < flatDays.length) {
      const nextDay = flatDays[nextIndex];
      onSelectDay(nextDay);
      if (mode === "compact") {
        compactRefs.current.get(nextDay)?.focus();
      } else {
        desktopRefs.current[nextIndex]?.focus();
      }
      return;
    }

    const cur = parseIsoDate(flatDays[flatIndex]);
    const nextDay = toIsoDate(cur.year, cur.monthIndex, cur.day + delta);
    pendingFocus.current = { mode, day: nextDay };
    onSelectDay(nextDay);
  };

  const toggleAcademic = useCallback((event: CalendarAcademicItem, anchorEl: HTMLElement) => {
    setOpenedAcademic((prev) => (prev && prev.event.id === event.id ? null : { event, anchorEl }));
  }, []);

  const closeAcademic = useCallback(() => setOpenedAcademic(null), []);

  return (
    <section aria-labelledby="month-calendar-heading" className={CALENDAR_SECTION}>
      <div className={CALENDAR_HEADER}>
        <div className="flex min-h-11 w-full items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <h2
              id="month-calendar-heading"
              aria-live="polite"
              className="text-[20px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral tnum"
            >
              {year}년 {monthIndex + 1}월
            </h2>
            {isOtherMonth && onGoToday && (
              <button
                type="button"
                onClick={onGoToday}
                className="pressable inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[8px] px-2.5 text-[14px] font-semibold text-fg-neutral-muted hover:bg-layer-fill hover:text-fg-neutral"
              >
                오늘
              </button>
            )}
          </div>
          <div className="-mr-2.5 flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => onMoveMonth(-1)}
              aria-label="이전 달"
              className={MONTH_ARROW}
            >
              <CaretLeft size={20} aria-hidden />
            </button>
            <button
              type="button"
              onClick={() => onMoveMonth(1)}
              aria-label="다음 달"
              className={MONTH_ARROW}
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

        {loading ? (
          <CalendarGridSkeleton />
        ) : (
          <>
            <div className="md:hidden" style={weeksStyle(weeks.length)}>
              {weeks.map((week, weekIdx) => (
                <div key={week[0]} className={PHONE_WEEK}>
                  <div className="absolute inset-0 grid grid-cols-7">
                    {week.map((day, colIdx) => {
                      const flatIndex = weekIdx * 7 + colIdx;
                      const isToday = day === today;
                      const isSelected = day === selectedDay;
                      const summary = daySummaries.get(day);

                      return (
                        <button
                          key={day}
                          ref={(el) => {
                            if (el) compactRefs.current.set(day, el);
                            else compactRefs.current.delete(day);
                          }}
                          type="button"
                          tabIndex={day === focusableDay ? 0 : -1}
                          onClick={() => pickDay(day)}
                          onKeyDown={(e) => onDayKeyDown(e, flatIndex, "compact")}
                          aria-pressed={isSelected}
                          aria-current={isToday ? "date" : undefined}
                          aria-label={buildDayAriaLabel(day, summary)}
                          className="h-full w-full min-w-0 cursor-pointer rounded-[6px] transition-colors hover:bg-layer-fill focus-visible:z-20 focus-visible:-outline-offset-2"
                        />
                      );
                    })}
                  </div>

                  <div
                    aria-hidden="true"
                    className="pointer-events-none relative z-10 grid h-[1.875rem] grid-cols-7 items-center text-center"
                  >
                    {week.map((day) => {
                      const inMonth = day >= monthStart && day <= monthEnd;
                      const isToday = day === today;
                      const isSelected = day === selectedDay;
                      return (
                        <span key={day} className="flex min-w-0 items-center justify-center">
                          <span
                            className={`inline-flex aspect-square w-[min(1.5rem,100%)] items-center justify-center rounded-full text-[0.8125rem] leading-none transition-colors duration-150 tnum ${dayCircleClass(
                              { isSelected, isToday, inMonth, isRed: isRedDay(day) },
                            )}`}
                          >
                            {Number(day.slice(8, 10))}
                          </span>
                        </span>
                      );
                    })}
                  </div>

                  <PeriodLine weekDays={week} period={marked} />
                  <WeekBars layout={mobileLayouts[weekIdx]} interactive={false} today={today} />
                </div>
              ))}
            </div>

            <div
              ref={desktopGridRef}
              role="grid"
              aria-labelledby="month-calendar-heading"
              className={DESKTOP_GRID}
              style={weeksStyle(weeks.length)}
            >
              {weeks.map((week, weekIdx) => (
                <div key={week[0]} role="row" className={DESKTOP_WEEK}>
                  <div aria-hidden="true" className="absolute inset-0 grid grid-cols-7">
                    {week.map((day) => (
                      <div
                        key={day}
                        onClick={() => pickDay(day)}
                        className="h-full min-w-0 cursor-pointer rounded-[6px] transition-colors hover:bg-layer-fill"
                      />
                    ))}
                  </div>

                  <div className="pointer-events-none relative z-10 grid grid-cols-7">
                    {week.map((day, colIdx) => {
                      const flatIndex = weekIdx * 7 + colIdx;
                      const inMonth = day >= monthStart && day <= monthEnd;
                      const isToday = day === today;
                      const isSelected = day === selectedDay;
                      const summary = daySummaries.get(day);

                      return (
                        <div key={day} role="gridcell" className="flex min-w-0 justify-center pt-1 pb-0.5">
                          <button
                            ref={(el) => {
                              desktopRefs.current[flatIndex] = el;
                            }}
                            type="button"
                            tabIndex={day === focusableDay ? 0 : -1}
                            onClick={(e) => {
                              e.stopPropagation();
                              pickDay(day);
                            }}
                            onKeyDown={(e) => onDayKeyDown(e, flatIndex, "desktop")}
                            aria-pressed={isSelected}
                            aria-current={isToday ? "date" : undefined}
                            aria-label={buildDayAriaLabel(day, summary)}
                            className="pointer-events-auto inline-flex h-[2rem] w-[2rem] cursor-pointer items-center justify-center rounded-full focus-visible:z-20"
                          >
                            <span
                              className={`inline-flex h-[1.75rem] w-[1.75rem] items-center justify-center rounded-full text-[0.875rem] leading-none transition-colors duration-150 tnum ${dayCircleClass(
                                { isSelected, isToday, inMonth, isRed: isRedDay(day) },
                              )}`}
                            >
                              {Number(day.slice(8, 10))}
                            </span>
                          </button>
                        </div>
                      );
                    })}
                  </div>

                  <PeriodLine weekDays={week} period={marked} />
                  <WeekBars
                    layout={desktopLayouts[weekIdx]}
                    today={today}
                    interactive
                    openNoticeId={openNoticeId}
                    openedAcademicId={openedAcademic?.event.id ?? null}
                    onOpenNotice={onOpenNotice}
                    onToggleAcademic={toggleAcademic}
                    onSelectDay={pickDay}
                  />
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {openedAcademic && (
        <AcademicEventPopover
          event={openedAcademic.event}
          anchorEl={openedAcademic.anchorEl}
          onClose={closeAcademic}
        />
      )}
    </section>
  );
}
