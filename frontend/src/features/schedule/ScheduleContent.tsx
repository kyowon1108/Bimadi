"use client";

import { DownloadSimple } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { NoticeDetailPanel } from "@/features/notices/NoticeDetailPanel";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { useRemoveSaved } from "@/features/notices/useRemoveSaved";
import { UPCOMING_WATCHES_KEY } from "@/features/notices/useUpcomingWatches";
import { TaskPage } from "@/features/term/TaskPage";
import type { RowActions } from "@/features/term/TaskRow";
import { taskPeriod } from "@/features/term/termText";
import { findTask, TERM_KEY, useTerm } from "@/features/term/useTerm";
import { api } from "@/shared/api/client";
import type { BookmarkRecord, NoticeSummary } from "@/shared/api/types";
import { nowInSeoul } from "@/shared/lib/format";
import { useMedia } from "@/shared/lib/useMedia";
import { useNoticePanel } from "@/shared/lib/useNoticePanel";
import { withQuery } from "@/shared/lib/withQuery";
import { AppShell, TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { SidePanel } from "@/shared/ui/SidePanel";
import { TextTabs } from "@/shared/ui/TextTabs";
import {
  type AcademicItem,
  parseScheduleTab,
  parseValidIsoDate,
  type ScheduleTab,
  toCalendarAcademicItems,
  toCalendarSavedItems,
} from "./agendaData";
import { DayColumn } from "./DayColumn";
import { DaySheet } from "./DaySheet";
import { isHiddenAcademicEvent, toIsoDate } from "./lanes";
import { MonthCalendar } from "./MonthCalendar";
import {
  AGENDA_COL,
  AGENDA_SECTION,
  CALENDAR_COL,
  DESKTOP_HEADER_LINK,
  NARROW_TABS,
  PartialErrorBanner,
  SCHEDULE_GRID,
  ScheduleGridSkeleton,
  scrollStreamToMonth,
  useTodayInSeoul,
} from "./ScheduleShell";
import { ScheduleStream, ScheduleStreamSkeleton } from "./ScheduleStream";
import { buildScheduleStream } from "./scheduleStream";

const NO_BOOKMARKS: BookmarkRecord[] = [];
const NO_EVENTS: AcademicItem[] = [];
const NO_HOLIDAYS: { date: string; name: string }[] = [];

function isFirstLoad(query: { isPending: boolean; errorUpdateCount: number }): boolean {
  return query.isPending && query.errorUpdateCount === 0;
}

interface TaskBar {
  open: boolean;
  close: () => void;
}
const NO_TASK_BAR: TaskBar = { open: false, close: () => {} };

function ScheduleInner({ onTaskBar }: { onTaskBar: (bar: TaskBar) => void }) {
  const qc = useQueryClient();
  const router = useRouter();
  const params = useSearchParams();
  const isAllView = params.get("view") === "all";
  const today = useTodayInSeoul();
  const urlDate = parseValidIsoDate(params.get("date"));
  const urlTab = parseScheduleTab(params);
  const initialDay = urlDate ?? today;

  useEffect(() => {
    if (isAllView) router.replace("/list/?sort=deadline");
  }, [isAllView, router]);

  const [cursor, setCursor] = useState(() => ({
    year: Number(initialDay.slice(0, 4)),
    monthIndex: Number(initialDay.slice(5, 7)) - 1,
  }));
  const [selectedDay, setSelectedDay] = useState(initialDay);
  const [sheetDay, setSheetDay] = useState<string | null>(null);
  const [openDay, setOpenDay] = useState(params.has("task") ? null : urlDate);
  const [tab, setTab] = useState(urlTab);
  const [marked, setMarked] = useState<{ start: string; end: string } | null>(null);
  const agendaScrollRef = useRef<HTMLElement>(null);
  const narrowListRef = useRef<HTMLDivElement>(null);
  const pendingMonthScrollRef = useRef<{ monthKey: string; snapToTop: boolean } | null>(null);
  const lastUrlDateRef = useRef<string | null>(urlDate);
  const lastUrlTabRef = useRef(urlTab);
  const lastTodayRef = useRef(today);
  const focusMobileDayRef = useRef<((day: string) => void) | null>(null);

  const bookmarks = useQuery({ queryKey: ["bookmarks"], queryFn: api.getBookmarks });
  const calendar = useQuery({ queryKey: ["calendar"], queryFn: api.getCalendar });
  const me = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const watches = useQuery({
    queryKey: UPCOMING_WATCHES_KEY,
    queryFn: api.getUpcomingWatches,
    retry: false,
  });
  const term = useTerm();
  const wide = useMedia("(min-width: 1280px)");

  const saved = bookmarks.data?.items ?? NO_BOOKMARKS;
  const academic = useMemo(
    () =>
      (calendar.data?.academic_events ?? NO_EVENTS).filter(
        (e) => !isHiddenAcademicEvent(e.title, me.data?.student),
      ),
    [calendar.data?.academic_events, me.data?.student],
  );
  const watchedIds = useMemo(() => new Set(watches.data?.ids ?? []), [watches.data?.ids]);

  const hasBookmarks = bookmarks.data !== undefined;
  const hasCalendar = calendar.data !== undefined;
  const hasTerm = term.data !== undefined;

  const replaceScheduleUrl = useCallback(
    (patch: { tab?: ScheduleTab; date?: string | null }) => {
      if (patch.tab !== undefined) lastUrlTabRef.current = patch.tab;
      if (patch.date !== undefined) lastUrlDateRef.current = patch.date;
      if (typeof window === "undefined") return;
      const next = new URLSearchParams(window.location.search);
      const now = patch.tab ?? lastUrlTabRef.current;
      if (now === "saved") next.delete("view");
      else next.set("view", now);
      if (patch.tab !== undefined) next.delete("task");
      if (patch.date !== undefined) {
        if (patch.date) next.set("date", patch.date);
        else next.delete("date");
      }
      window.history.replaceState(
        patch.tab === undefined ? window.history.state : null,
        "",
        withQuery("/schedule/", next),
      );
    },
    [],
  );

  useEffect(() => {
    if (isAllView || urlTab === lastUrlTabRef.current) return;
    if (typeof window !== "undefined") {
      const liveTab = parseScheduleTab(new URLSearchParams(window.location.search));
      if (liveTab !== urlTab) return;
    }
    lastUrlTabRef.current = urlTab;
    setTab(urlTab);
  }, [isAllView, urlTab]);

  const bookmarkByNoticeId = useMemo(
    () => new Map(saved.map((b) => [b.notice_id, b])),
    [saved],
  );

  const panelNotices = useMemo(() => {
    const byId = new Map<string, NoticeSummary>();
    for (const b of saved) byId.set(b.notice_id, b.notice);
    const tasks = term.data ? [...term.data.now, ...term.data.waiting, ...term.data.finished] : [];
    for (const t of tasks) {
      if (t.notice && !byId.has(t.notice.id)) byId.set(t.notice.id, t.notice);
      if (t.bell?.kind === "save" && !byId.has(t.bell.notice.id)) {
        byId.set(t.bell.notice.id, t.bell.notice);
      }
    }
    return Array.from(byId.values());
  }, [saved, term.data]);

  const isCalendarLoading = isFirstLoad(bookmarks) || isFirstLoad(calendar);
  const isListLoading = isFirstLoad(term) || isFirstLoad(calendar);
  const isRetryingCalendar =
    (!hasBookmarks && bookmarks.isFetching) || (!hasCalendar && calendar.isFetching);
  const isRetryingList =
    (!hasTerm && term.isFetching) || (!hasCalendar && calendar.isFetching);

  const retryCalendarMissing = useCallback(() => {
    if (isRetryingCalendar) return;
    if (!hasBookmarks) void bookmarks.refetch();
    if (!hasCalendar) void calendar.refetch();
  }, [bookmarks, calendar, hasBookmarks, hasCalendar, isRetryingCalendar]);

  const retryListMissing = useCallback(() => {
    if (isRetryingList) return;
    if (!hasTerm) void term.refetch();
    if (!hasCalendar) void calendar.refetch();
    if (!hasBookmarks) void bookmarks.refetch();
  }, [bookmarks, calendar, hasBookmarks, hasCalendar, hasTerm, isRetryingList, term]);

  const panel = useNoticePanel({
    items: panelNotices,
    basePath: "/schedule/",
  });

  const focusRestoredNotice = useCallback((noticeId: string) => {
    requestAnimationFrame(() => {
      if (document.activeElement !== document.body) return;
      const href = `/notice/?id=${encodeURIComponent(noticeId)}`;
      agendaScrollRef.current
        ?.querySelector<HTMLElement>(`a[href="${CSS.escape(href)}"]`)
        ?.focus({ preventScroll: true });
    });
  }, []);
  const removeSaved = useRemoveSaved(focusRestoredNotice);
  const handleRemoveSavedById = useCallback(
    (noticeId: string) => {
      const found = bookmarkByNoticeId.get(noticeId);
      if (found) void removeSaved({ ...found.notice, id: found.notice_id }, found);
    },
    [bookmarkByNoticeId, removeSaved],
  );

  useEffect(() => {
    if (urlDate === lastUrlDateRef.current) return;
    if (typeof window !== "undefined") {
      const liveDate = parseValidIsoDate(new URLSearchParams(window.location.search).get("date"));
      if (liveDate !== urlDate) return;
    }
    lastUrlDateRef.current = urlDate;
    const nextDay = urlDate ?? today;
    setCursor({
      year: Number(nextDay.slice(0, 4)),
      monthIndex: Number(nextDay.slice(5, 7)) - 1,
    });
    setSelectedDay(nextDay);
  }, [today, urlDate]);

  useEffect(() => {
    const before = lastTodayRef.current;
    if (before === today) return;
    lastTodayRef.current = today;
    void qc.invalidateQueries({ queryKey: ["bookmarks"] });
    void qc.invalidateQueries({ queryKey: TERM_KEY });
    if (lastUrlDateRef.current !== null || selectedDay !== before) return;
    setCursor({ year: Number(today.slice(0, 4)), monthIndex: Number(today.slice(5, 7)) - 1 });
    setSelectedDay(today);
  }, [qc, selectedDay, today]);

  const openFromCalendar = useCallback(
    (noticeId: string) => {
      if (window.matchMedia("(min-width: 1280px)").matches) panel.open(noticeId);
      else router.push(`/notice/?id=${encodeURIComponent(noticeId)}`);
    },
    [panel, router],
  );

  const syncDateParam = useCallback(
    (day: string) => {
      panel.detachHistory();
      replaceScheduleUrl({ date: day === today ? null : day });
    },
    [panel, replaceScheduleUrl, today],
  );

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1280px)");
    const onChange = (e: MediaQueryListEvent) => {
      if (e.matches) setSheetDay(null);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const handleCloseDaySheet = useCallback(() => {
    const closingDay = sheetDay;
    setSheetDay(null);
    if (closingDay) {
      requestAnimationFrame(() => {
        focusMobileDayRef.current?.(closingDay);
      });
    }
  }, [sheetDay]);

  const handleChangeTab = useCallback(
    (next: ScheduleTab) => {
      if (next === tab) return;
      setSheetDay(null);
      setTab(next);
      panel.detachHistory();
      replaceScheduleUrl(next === "saved" && !wide ? { tab: next, date: null } : { tab: next });
    },
    [panel, replaceScheduleUrl, tab, wide],
  );

  const handleSelectDay = useCallback(
    (day: string) => {
      setSelectedDay(day);
      setMarked(null);
      const y = Number(day.slice(0, 4));
      const m = Number(day.slice(5, 7)) - 1;
      setCursor((prev) =>
        prev.year === y && prev.monthIndex === m ? prev : { year: y, monthIndex: m },
      );
      syncDateParam(day);
    },
    [syncDateParam],
  );

  const handleOpenDay = useCallback(
    (day: string) => {
      if (wide) setOpenDay(day);
      else setSheetDay(day);
    },
    [wide],
  );

  const taskKey = isAllView ? null : params.get("task");
  const task = findTask(term.data, taskKey);
  const listScroll = useRef({ page: 0, column: 0 });
  const shownTaskKey = useRef<string | null>(null);

  const navigateMonth = useCallback(
    (first: string, nextDay: string, snapToTop: boolean) => {
      const monthKey = first.slice(0, 7);
      setCursor({ year: Number(first.slice(0, 4)), monthIndex: Number(first.slice(5, 7)) - 1 });
      setSelectedDay(nextDay);
      setOpenDay(null);
      if (taskKey) {
        // 데스크톱에서 할 일을 연 채 달을 넘기면 할 일을 닫고 목록이 보인 뒤 그 달로 스크롤한다.
        pendingMonthScrollRef.current = { monthKey, snapToTop };
        const next = new URLSearchParams(window.location.search);
        next.delete("task");
        if (nextDay === today) next.delete("date");
        else next.set("date", nextDay);
        lastUrlDateRef.current = nextDay === today ? null : nextDay;
        window.history.replaceState(null, "", withQuery("/schedule/", next));
        return;
      }
      syncDateParam(nextDay);
      requestAnimationFrame(() =>
        scrollStreamToMonth(agendaScrollRef.current, monthKey, today, snapToTop),
      );
    },
    [syncDateParam, taskKey, today],
  );

  const moveMonth = useCallback(
    (delta: number) => {
      const first = toIsoDate(cursor.year, cursor.monthIndex + delta, 1);
      const nextDay = first.slice(0, 7) === today.slice(0, 7) ? today : first;
      navigateMonth(first, nextDay, false);
    },
    [cursor.monthIndex, cursor.year, navigateMonth, today],
  );

  const goToday = useCallback(() => {
    navigateMonth(today, today, true);
  }, [navigateMonth, today]);

  const openTask = useCallback((key: string) => {
    listScroll.current = { page: window.scrollY, column: agendaScrollRef.current?.scrollTop ?? 0 };
    setOpenDay(null);
    const next = new URLSearchParams(window.location.search);
    next.set("task", key);
    next.delete("open");
    window.history.pushState({ fromList: true }, "", `/schedule/?${next.toString()}`);
  }, []);

  const rowActions = useMemo<RowActions>(
    () => ({
      onOpenTask: openTask,
      onShow: (picked) => {
        shownTaskKey.current = picked.key;
        const period = taskPeriod(picked);
        setMarked(period);
        if (!period) return;
        const month = period.start > today ? period.start : period.end;
        setCursor({ year: Number(month.slice(0, 4)), monthIndex: Number(month.slice(5, 7)) - 1 });
      },
    }),
    [openTask, today],
  );

  useEffect(() => {
    if (!task) {
      if (shownTaskKey.current !== null) {
        shownTaskKey.current = null;
        setMarked(null);
      }
      return;
    }
    if (shownTaskKey.current === task.key) return;
    shownTaskKey.current = task.key;
    const period = taskPeriod(task);
    setMarked(period);
    if (period && !urlDate) {
      const month = period.start > today ? period.start : period.end;
      setCursor({ year: Number(month.slice(0, 4)), monthIndex: Number(month.slice(5, 7)) - 1 });
    }
  }, [task, today, urlDate]);

  const closeTask = useCallback(() => {
    if (window.history.state?.fromList) {
      window.history.back();
      return;
    }
    const next = new URLSearchParams(window.location.search);
    next.delete("task");
    window.history.replaceState(null, "", withQuery("/schedule/", next));
  }, []);

  useEffect(() => {
    const onPop = () => setOpenDay(null);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const isGone =
    taskKey !== null && term.data !== undefined && !term.isFetching && task === null;
  useEffect(() => {
    if (isGone) closeTask();
  }, [closeTask, isGone]);

  const closeDay = useCallback(() => {
    setOpenDay(null);
    if (taskKey) closeTask();
    agendaScrollRef.current?.focus({ preventScroll: true });
  }, [closeTask, taskKey]);

  // URL taskKey가 아니라 실제 그려진 task.key로 비교해야 직접 주소 진입 시 초점이 제목으로 간다.
  const renderedTaskKey = task?.key ?? null;
  const lastTaskKey = useRef<string | null>(null);
  useLayoutEffect(() => {
    const before = lastTaskKey.current;
    lastTaskKey.current = renderedTaskKey;
    if (before === renderedTaskKey) return;
    if (renderedTaskKey) {
      window.scrollTo(0, 0);
      agendaScrollRef.current?.scrollTo(0, 0);
      document.getElementById("task-title")?.focus({ preventScroll: true });
      return;
    }
    const pendingScroll = pendingMonthScrollRef.current;
    if (pendingScroll) {
      pendingMonthScrollRef.current = null;
      scrollStreamToMonth(
        agendaScrollRef.current,
        pendingScroll.monthKey,
        today,
        pendingScroll.snapToTop,
      );
      return;
    }
    const row = before
      ? document.querySelector<HTMLElement>(`[data-task="${CSS.escape(before)}"]`)
      : null;
    if (row) {
      window.scrollTo(0, listScroll.current.page);
      agendaScrollRef.current?.scrollTo(0, listScroll.current.column);
      row.focus({ preventScroll: true });
      return;
    }
    window.scrollTo(0, 0);
    agendaScrollRef.current?.scrollTo(0, 0);
    (agendaScrollRef.current ?? narrowListRef.current)?.focus({ preventScroll: true });
  }, [renderedTaskKey, today]);

  const taskOpen = task !== null;
  useEffect(() => {
    onTaskBar(taskOpen ? { open: true, close: closeTask } : NO_TASK_BAR);
  }, [closeTask, onTaskBar, taskOpen]);

  const now = useMemo(() => {
    const live = nowInSeoul();
    return live.startsWith(today) ? live : `${today}T00:00`;
  }, [today]);

  const stream = useMemo(
    () =>
      buildScheduleStream({
        view: term.data ?? null,
        academic,
        student: me.data?.student ?? null,
        watchedIds,
        now,
      }),
    [academic, me.data?.student, now, term.data, watchedIds],
  );

  const savedCalendarItems = useMemo(() => toCalendarSavedItems(saved), [saved]);
  const academicCalendarItems = useMemo(() => toCalendarAcademicItems(academic), [academic]);

  if (isAllView) return <ScheduleGridSkeleton />;

  const showNarrowList = !wide && (tab === "saved" || taskOpen);
  const showNarrowCalendar = !wide && !showNarrowList;
  const calendarDataReady = !isCalendarLoading && (hasBookmarks || hasCalendar);
  const dayShown = openDay !== null && openDay === selectedDay && calendarDataReady ? openDay : null;

  const listPartialError =
    !isListLoading && (hasTerm || hasCalendar) && !(hasTerm && hasCalendar)
      ? hasTerm
        ? "학사일정을 불러오지 못했어요"
        : "내 일정을 불러오지 못했어요"
      : "";

  const calendarPartialError =
    !isCalendarLoading && (hasBookmarks || hasCalendar) && !(hasBookmarks && hasCalendar)
      ? hasBookmarks
        ? "학사일정을 불러오지 못했어요"
        : "등록한 마감을 불러오지 못했어요"
      : "";

  const listBody = isListLoading ? (
    <ScheduleStreamSkeleton />
  ) : !hasTerm && !hasCalendar ? (
    <StateMessage
      kind="error"
      title="일정을 불러오지 못했어요"
      action={
        <button
          type="button"
          aria-disabled={isRetryingList || undefined}
          className={`${STATE_BUTTON} aria-disabled:opacity-50`}
          onClick={retryListMissing}
        >
          다시 시도
        </button>
      }
    />
  ) : (
    <>
      {task && (
        <TaskPage key={task.key} task={task} onClose={closeTask} onOpenNotice={panel.open} />
      )}
      <div hidden={taskOpen}>
        <ScheduleStream stream={stream} today={today} actions={rowActions} />
      </div>
    </>
  );

  return (
    <>
      <div className={SCHEDULE_GRID}>
        {!wide && !taskOpen && (
          <div className="w-full">
            <TextTabs tabs={NARROW_TABS} value={tab} onChange={handleChangeTab} label="일정 보기" />
          </div>
        )}

        {showNarrowList && (
          <div ref={narrowListRef} tabIndex={-1} className="flex min-w-0 flex-col gap-3 outline-none">
            {!taskOpen && listPartialError && (
              <PartialErrorBanner
                message={listPartialError}
                retrying={isRetryingList}
                onRetry={retryListMissing}
              />
            )}
            {listBody}
          </div>
        )}

        <div className={showNarrowList ? "hidden" : CALENDAR_COL}>
          {showNarrowCalendar && calendarPartialError && (
            <div className="mb-3">
              <PartialErrorBanner
                message={calendarPartialError}
                retrying={isRetryingCalendar}
                onRetry={retryCalendarMissing}
              />
            </div>
          )}
          {showNarrowCalendar && !isCalendarLoading && !hasBookmarks && !hasCalendar ? (
            <StateMessage
              kind="error"
              title="일정을 불러오지 못했어요"
              action={
                <button
                  type="button"
                  aria-disabled={isRetryingCalendar || undefined}
                  className={`${STATE_BUTTON} aria-disabled:opacity-50`}
                  onClick={retryCalendarMissing}
                >
                  다시 시도
                </button>
              }
            />
          ) : (
            <MonthCalendar
              year={cursor.year}
              monthIndex={cursor.monthIndex}
              today={today}
              selectedDay={selectedDay}
              openNoticeId={panel.activeId}
              loading={isCalendarLoading}
              savedItems={savedCalendarItems}
              academicItems={academicCalendarItems}
              marked={marked}
              onSelectDay={handleSelectDay}
              onOpenDay={handleOpenDay}
              onMoveMonth={moveMonth}
              onGoToday={goToday}
              onOpenNotice={openFromCalendar}
              holidays={calendar.data?.holidays ?? NO_HOLIDAYS}
              focusMobileDayRef={focusMobileDayRef}
            />
          )}
        </div>

        {wide && (
          <div className={AGENDA_COL}>
            {!dayShown && !taskOpen && listPartialError && (
              <PartialErrorBanner
                message={listPartialError}
                retrying={isRetryingList}
                onRetry={retryListMissing}
              />
            )}

            <section
              ref={agendaScrollRef}
              tabIndex={0}
              aria-label="일정 목록"
              data-agenda-scroll
              className={AGENDA_SECTION}
            >
              {dayShown ? (
                <DayColumn
                  day={dayShown}
                  today={today}
                  saved={saved}
                  academic={academic}
                  onClose={closeDay}
                  onOpenNotice={panel.open}
                  onRemoveSaved={handleRemoveSavedById}
                />
              ) : (
                listBody
              )}
            </section>
          </div>
        )}
      </div>

      <DaySheet
        day={sheetDay}
        today={today}
        saved={saved}
        academic={academic}
        onClose={handleCloseDaySheet}
        onRemoveSaved={handleRemoveSavedById}
      />

      <SidePanel {...panel.panelProps}>
        {panel.noticeId && (
          <NoticeDetailPanel
            noticeId={panel.noticeId}
            preview={panel.preview}
            onClose={panel.close}
            onSelectNotice={panel.open}
            onTitleChange={panel.setTitle}
          />
        )}
      </SidePanel>
    </>
  );
}

/** 1280px×700px 이상에서는 화면 높이에 딱 맞추고 오른쪽 목록만 넘긴다. */
export function ScheduleContent() {
  const bookmarks = useQuery({ queryKey: ["bookmarks"], queryFn: api.getBookmarks });
  const hasRegistered = Boolean(
    bookmarks.data?.items.some((b) =>
      b.deadlines !== undefined ? b.deadlines.length > 0 : Boolean(b.selected_ends_at),
    ),
  );
  const [taskBar, setTaskBar] = useState(NO_TASK_BAR);

  return (
    <AppShell
      variant={taskBar.open ? "standard" : "root"}
      title="일정"
      onBack={taskBar.close}
      fit="xl"
      actions={
        hasRegistered &&
        !taskBar.open && (
          <a
            href="/api/v1/calendar.ics"
            download="bimadi.ics"
            aria-label="달력 앱에 넣기"
            title="달력 앱에 넣기"
            className={TOP_BAR_ICON_BUTTON}
          >
            <DownloadSimple size={22} aria-hidden />
          </a>
        )
      }
    >
      <div
        className={`${PAGE} ${PAGE_X} flex flex-col gap-5 pb-6 pt-2 md:gap-6 md:py-6 [@media(min-width:1280px)_and_(min-height:700px)]:h-full [@media(min-width:1280px)_and_(min-height:700px)]:min-h-0`}
      >
        <div className="contents md:flex md:min-h-11 md:shrink-0 md:items-center md:justify-between md:gap-4">
          <h1 className="sr-only text-[24px] font-bold leading-[1.35] tracking-[-0.025em] text-fg-neutral md:not-sr-only">
            일정
          </h1>
          <div className="-mr-2.5 hidden flex-wrap items-center gap-1 md:flex">
            {hasRegistered && (
              <a
                href="/api/v1/calendar.ics"
                download="bimadi.ics"
                className={DESKTOP_HEADER_LINK}
              >
                <DownloadSimple size={16} aria-hidden />
                달력 앱에 넣기
              </a>
            )}
          </div>
        </div>

        <Suspense fallback={<ScheduleGridSkeleton />}>
          <ScheduleInner onTaskBar={setTaskBar} />
        </Suspense>
      </div>
    </AppShell>
  );
}
