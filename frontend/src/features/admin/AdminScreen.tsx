"use client";

import { keepPreviousData, type UseQueryResult, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { useToast } from "@/shared/ui/Toast";
import { adminApi, type Dashboard, type Inbox, isLockedOut, type TimeRange, type Upkeep } from "./adminApi";
import styles from "./admin.module.css";
import { AlertStrip } from "./AlertStrip";
import { tabOfSignal, troubles } from "./alertText";
import { BottomNav } from "./BottomNav";
import { CursorContext, CursorStore } from "./charts/cursor";
import { DashboardContext } from "./charts/DashboardContext";
import type { ControlsProps } from "./Controls";
import { countOf, decisionsOf } from "./decisions";
import { LoginForm } from "./LoginForm";
import { NoticeScreen } from "./NoticeScreen";
import { PageHead } from "./PageHead";
import { PausedStrip } from "./PausedStrip";
import type { TabCounts, TabId } from "./places";
import { ADMIN_KEY, dashboardQuery, inboxQuery, pausesQuery, upkeepQuery } from "./queries";
import { SideRail } from "./SideRail";
import { CalendarTab } from "./tabs/CalendarTab";
import { CollectTab } from "./tabs/CollectTab";
import { InboxTab } from "./tabs/InboxTab";
import { ServerTab } from "./tabs/ServerTab";
import { TodayTab } from "./tabs/TodayTab";
import { VisitsTab } from "./tabs/VisitsTab";
import { type Preferences, REFRESH, usePreferences } from "./usePreferences";
import { usePlace } from "./usePlace";
import { useTheme } from "./useTheme";
import { useTimeRange } from "./useTimeRange";

/** 주인만 보는 화면. 다른 화면에서는 이곳으로 잇지 않는다. */
export function AdminScreen() {
  const [preferences, change] = usePreferences();
  const { range, choose, move } = useTimeRange();
  const theme = useTheme();
  return (
    <main className={styles.root}>
      {range && <Gate range={range} onRange={choose} onMove={move} preferences={preferences} onPreferences={change} theme={theme} />}
    </main>
  );
}

interface GateProps {
  range: TimeRange;
  onRange: (range: TimeRange) => void;
  onMove: ReturnType<typeof useTimeRange>["move"];
  preferences: Preferences;
  onPreferences: (part: Partial<Preferences>) => void;
  theme: ReturnType<typeof useTheme>;
}

/** 들어왔으면 대시보드, 아니면 토큰을 묻는다. */
function Gate({ range, onRange, onMove, preferences, onPreferences, theme }: GateProps) {
  const qc = useQueryClient();
  const toast = useToast();
  const refreshMs = REFRESH[preferences.refresh];
  const board = useQuery({ ...dashboardQuery(range, refreshMs), placeholderData: keepPreviousData });
  // 오늘의 줄과 메뉴의 수. 둘 다 읽은 뒤에 보여야 뒤늦게 줄이 끼어들지 않는다
  const inbox = useQuery(inboxQuery("new", 50, refreshMs));
  const upkeep = useQuery(upkeepQuery(refreshMs));
  const leave = useMutation({
    mutationFn: adminApi.leave,
    onSuccess: () => qc.resetQueries({ queryKey: ADMIN_KEY }),
    onError: () => toast("나가지 못했어요", { failed: true }),
  });

  if (isLockedOut(board.error)) return <LoginForm onEnter={() => qc.resetQueries({ queryKey: ADMIN_KEY })} />;
  if (!board.data) {
    if (!board.isError) return null;
    return (
      <div className={styles.login}>
        <p role="alert" className={styles.critical}>
          불러오지 못했어요 ({board.error.message})
        </p>
        <button type="button" onClick={() => board.refetch()} className={BUTTON_SECONDARY}>
          다시 시도
        </button>
      </div>
    );
  }
  return (
    <Board
      data={board.data}
      inbox={inbox}
      upkeep={upkeep}
      range={range}
      onRange={onRange}
      onMove={onMove}
      controls={{
        refresh: preferences.refresh,
        onRefreshEvery: (refresh) => onPreferences({ refresh }),
        theme: theme.theme,
        onTheme: theme.toggle,
        onLeave: board.data.needs_token ? () => leave.mutate() : undefined,
      }}
      refreshMs={refreshMs}
      isStale={board.isError}
      isFetching={board.isFetching}
      isPlaceholder={board.isPlaceholderData}
      onRefresh={() => qc.invalidateQueries({ queryKey: ADMIN_KEY })}
    />
  );
}

interface BoardProps extends Pick<GateProps, "range" | "onRange" | "onMove"> {
  data: Dashboard;
  /** 대시보드와 따로 읽는다 */
  inbox: UseQueryResult<Inbox>;
  upkeep: UseQueryResult<Upkeep>;
  controls: ControlsProps;
  refreshMs: number;
  isStale: boolean;
  isFetching: boolean;
  isPlaceholder: boolean;
  onRefresh: () => void;
}

/** 누른 줄이 가려지면 초점이 사라진다. 새로 열린 곳으로 옮긴다 */
const focusOn = (section: HTMLElement | null) => section?.focus({ preventScroll: true });

/** 메뉴와 고른 탭 하나. 안 보는 탭의 그래프는 그리지 않는다. */
function Board({ data, inbox, upkeep, range, onRange, onMove, controls, refreshMs, isStale, isFetching, isPlaceholder, onRefresh }: BoardProps) {
  const { tab, noticeId } = usePlace();
  const [cursor] = useState(() => new CursorStore());
  const { data: planned } = upkeep;
  const pauses = useQuery(pausesQuery(refreshMs));
  const isRead = !upkeep.isPending && !inbox.isPending;
  const rows = useMemo(() => (isRead ? decisionsOf(planned?.to_decide ?? [], inbox.data, data) : null), [isRead, planned, inbox.data, data]);
  // 하나라도 읽지 못했거나 옛 값이면 정할 것이 없다고 말하지 않는다
  const isUnsure = isStale || upkeep.isError || inbox.isError || pauses.isError || (upkeep.isSuccess && !upkeep.data.to_decide);
  const firing = data.alerts.filter((a) => a.status === "firing");
  const firingAt = (id: TabId) => firing.filter((a) => tabOfSignal(a.signal) === id).length;
  const counts: TabCounts = {
    today: rows ? countOf(rows) : 0,
    inbox: inbox.data?.counts.new ?? 0,
    collect: Math.max(troubles(data), firingAt("collect")),
    server: firingAt("server"),
  };
  const shown = useMemo(() => ({ data, zoom: (from: number, to: number) => onRange({ from, to }) }), [data, onRange]);
  // 새 자료의 점은 앞의 것과 때가 다르다. 고른 자리를 남기면 다른 때를 가리킨다
  const { start, step } = data.window;
  useEffect(() => cursor.clear(), [cursor, start, step, tab.id]);
  // 다른 탭을 보고 있어도 브라우저 탭 이름에서 안다
  const waiting = (counts.today ?? 0) + firing.length;
  useEffect(() => {
    document.title = `${waiting ? `(${waiting}) ` : ""}비마디 관리`;
  }, [waiting]);

  const bodies: Record<TabId, () => ReactNode> = {
    today: () => <TodayTab rows={rows} isUnsure={isUnsure} onRetry={onRefresh} />,
    inbox: () => <InboxTab refreshMs={refreshMs} />,
    calendar: () => <CalendarTab refreshMs={refreshMs} />,
    visits: () => <VisitsTab data={data} />,
    collect: () => <CollectTab data={data} />,
    server: () => <ServerTab data={data} pauses={pauses} />,
  };
  const board = { at: data.now, isStale };
  const calendar = upkeep.data ? { at: upkeep.dataUpdatedAt / 1000, isStale: upkeep.isError } : board;
  // 오늘은 둘을 함께 보인다. 더 오래된 때를 적는다
  const today = { at: Math.min(board.at, calendar.at), isStale: isUnsure };
  const readAt = noticeId ? board : tab.id === "today" ? today : tab.id === "calendar" ? calendar : board;
  return (
    <div className={styles.frame}>
      <SideRail now={tab.id} counts={counts} controls={controls} />
      <div className={styles.page}>
        <PageHead
          title={noticeId ? "공지" : tab.name}
          backTo={noticeId ? `#${tab.id}` : undefined}
          range={tab.timed && !noticeId ? { range, onRange, onMove: (by) => onMove(data.window, by), isChanging: isPlaceholder } : undefined}
          read={{ ...readAt, isFetching, onRefresh }}
        />
        {tab.id === "today" && !noticeId && <PausedStrip switches={pauses.data?.items ?? []} />}
        {/* 첫 화면에는 울린 것만 둔다 */}
        <AlertStrip alerts={tab.id === "today" ? firing : data.alerts} now={data.now} />
        <DashboardContext.Provider value={shown}>
          <CursorContext.Provider value={cursor}>
            {/* 공지를 보는 동안에도 열어 둔 탭을 치우지 않는다. 돌아오면 고른 것과 편 것이 그대로다 */}
            <section key={tab.id} hidden={Boolean(noticeId)} aria-label={tab.name} data-tab={tab.id} className={`${styles.grid} ${isPlaceholder ? styles.stale : ""}`}>
              {bodies[tab.id]()}
            </section>
            {noticeId && (
              <section key={noticeId} ref={focusOn} tabIndex={-1} aria-label="공지" data-tab="notice" className={styles.grid}>
                <NoticeScreen id={noticeId} refreshMs={refreshMs} />
              </section>
            )}
          </CursorContext.Provider>
        </DashboardContext.Provider>
      </div>
      <BottomNav now={tab.id} counts={counts} controls={controls} />
    </div>
  );
}
