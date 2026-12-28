"use client";

import { CaretDown } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { NoticeDetailPanel } from "@/features/notices/NoticeDetailPanel";
import { SearchBox } from "@/features/search/SearchBox";
import { StaticSearchBox } from "@/features/search/StaticSearchBox";
import { RECOMMENDED_SEARCHES } from "@/features/search/searchParams";
import { api } from "@/shared/api/client";
import type { SuggestItem } from "@/shared/api/types";
import { LIST_PURPOSES } from "@/shared/lib/purposes";
import { useNoticePanel } from "@/shared/lib/useNoticePanel";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { Pagination } from "@/shared/ui/Pagination";
import { SidePanel } from "@/shared/ui/SidePanel";
import { StaticTextTabs } from "@/shared/ui/Skeleton";
import { TextTabs } from "@/shared/ui/TextTabs";
import { groupListNoticesByDate, isClosedOnDate } from "./dateGroups";
import { buildSourceMaps, orderListNotices } from "./listParams";
import { NoticeTabResults, NoticeTabSkeleton } from "./NoticeTabResults";
import { PastTabResults } from "./PastTabResults";
import { SortControl } from "./SortControl";
import { SourceFilter } from "./SourceFilter";
import { UpcomingTabResults } from "./UpcomingTabResults";
import { useListSearch } from "./useListSearch";
import { useSeoulToday } from "./useSeoulToday";

const PAGE_SIZE = 20;
const PURPOSE_TABS = [{ id: "all", label: "전체" }, ...LIST_PURPOSES] as const;
const SEARCH_PLACEHOLDER = "장학금, 휴학, 공모전";
const PAST_SECTION_HEAD_PAD = "pt-2 md:pt-3";
const PAST_SECTION_HEAD_ROW =
  "flex items-baseline gap-1.5 border-b border-stroke-neutral-muted pb-2 text-[15px] font-bold leading-[1.4] tracking-[-0.015em] tnum";

function ListPageSkeleton() {
  return (
    <>
      <div className={PAGE_X}>
        <StaticSearchBox placeholder={SEARCH_PLACEHOLDER} />
      </div>

      <div className={`mt-2 ${PAGE_X}`}>
        <StaticTextTabs tabs={PURPOSE_TABS} value="all" label="분류" />
      </div>

      <div className={`flex min-h-11 flex-wrap items-center justify-between gap-x-3 gap-y-1 ${PAGE_X}`}>
        <span className="-ml-2 inline-flex min-h-11 min-w-11 items-center gap-1 whitespace-nowrap px-2 text-[13px] font-semibold tracking-[-0.015em] text-fg-neutral-muted">
          <span>학과별</span>
          <CaretDown size={12} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
        </span>
        <div className="-mr-2 flex shrink-0 items-center">
          <div className="flex items-center md:hidden">
            <span className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-1 whitespace-nowrap px-2 text-[13px] font-bold tracking-[-0.015em] text-fg-neutral">
              <span>마감순</span>
              <CaretDown size={12} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
            </span>
            <span aria-hidden className="mx-0.5 h-3 w-px shrink-0 bg-stroke-neutral-muted" />
            <span className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center whitespace-nowrap px-2 text-[13px] font-normal tracking-[-0.015em] text-fg-neutral-subtle">
              예정 공지
            </span>
          </div>
          <div className="hidden items-center md:flex">
            <span className="inline-flex min-h-11 min-w-11 items-center justify-center whitespace-nowrap px-2 text-[13px] font-bold tracking-[-0.015em] text-fg-neutral">
              마감순
            </span>
            <span className="inline-flex min-h-11 min-w-11 items-center justify-center whitespace-nowrap px-2 text-[13px] font-normal tracking-[-0.015em] text-fg-neutral-subtle">
              최신순
            </span>
            <span aria-hidden className="mx-1 h-3 w-px shrink-0 bg-stroke-neutral-muted" />
            <span className="inline-flex min-h-11 min-w-11 items-center justify-center whitespace-nowrap px-2 text-[13px] font-normal tracking-[-0.015em] text-fg-neutral-subtle">
              예정 공지
            </span>
          </div>
        </div>
      </div>

      <div className={`mt-1 flex flex-col gap-6 ${PAGE_X}`}>
        <div className="flex flex-col gap-3">
          <NoticeTabSkeleton grouped />
        </div>
      </div>
    </>
  );
}

function ListContent() {
  const st = useListSearch();
  const today = useSeoulToday();
  const prevTodayRef = useRef(today);
  const tabRowRef = useRef<HTMLDivElement>(null);
  const listWrapRef = useRef<HTMLDivElement>(null);
  const settledHeightRef = useRef<number>(0);
  const [lockedMinHeight, setLockedMinHeight] = useState<number | null>(null);

  const { data: me, isSuccess: meReady } = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const sourcesRes = useQuery({
    queryKey: ["notices", "sources"],
    queryFn: api.getNoticeSources,
    enabled: !st.redirecting,
    retry: false,
    staleTime: 60_000,
  });
  const { colleges: sourceColleges } = useMemo(
    () => buildSourceMaps(sourcesRes.data),
    [sourcesRes.data],
  );

  const hasMyDepartment = Boolean(
    me?.student?.department.trim() || me?.student?.second_department.trim(),
  );
  const needsDepartment =
    (st.scope === "dept" || st.scope === "college") &&
    !st.scopeDepartment &&
    meReady &&
    !hasMyDepartment;

  // lastSeen.ts는 key[5] === ""인 목록 쿼리를 보관하므로 순서를 그대로 지킨다.
  const feed = useQuery({
    queryKey: ["notices", "list", st.purpose, st.scope, st.scopeDepartment, "", st.sort],
    queryFn: () =>
      api.getNotices({
        purpose: st.purpose,
        scope: st.scope,
        department: st.scopeDepartment || undefined,
        sort: st.sort,
        include_closed: true,
      }),
    enabled: !st.redirecting && !st.isUpcoming,
    placeholderData: (previous) => previous,
  });

  const refetchFeed = feed.refetch;
  useEffect(() => {
    if (prevTodayRef.current === today) return;
    prevTodayRef.current = today;
    void refetchFeed();
  }, [refetchFeed, today]);

  const orderedNotices = useMemo(
    () => orderListNotices(feed.data?.items ?? [], st.sort, false, today),
    [feed.data?.items, st.sort, today],
  );

  const hasOpenNotice = useMemo(
    () => orderedNotices.some((n) => !isClosedOnDate(n, today)),
    [orderedNotices, today],
  );
  const shouldLoadDeptPast =
    !st.redirecting &&
    !st.isUpcoming &&
    st.purpose === "all" &&
    (st.scope === "dept" || st.scope === "college") &&
    !needsDepartment &&
    !feed.isPending &&
    !(feed.isError && !feed.data) &&
    !hasOpenNotice;
  const deptPastRequestPage =
    orderedNotices.length === 0 ? Math.min(100, Math.max(1, st.requestedPage)) : 1;
  const deptPastRes = useQuery({
    queryKey: [
      "notices",
      "past",
      "source",
      st.scope,
      st.scopeDepartment,
      me?.student?.department ?? "",
      me?.student?.second_department ?? "",
      deptPastRequestPage,
    ],
    queryFn: () => api.getPastNoticesOf(st.scope, st.scopeDepartment, deptPastRequestPage),
    enabled: shouldLoadDeptPast,
    placeholderData: (previous) => previous,
    retry: false,
  });
  const deptPastData = shouldLoadDeptPast ? deptPastRes.data : undefined;
  const deptPastItems = useMemo(() => deptPastData?.items ?? [], [deptPastData]);
  const deptPastTotal = deptPastData?.total ?? 0;

  const panel = useNoticePanel({
    items: orderedNotices,
    basePath: "/list/",
  });
  st.detachHistoryRef.current = panel.detachHistory;

  const handleSuggestPick = useCallback(
    (item: SuggestItem) => {
      st.submitSearch(item.text);
    },
    [st],
  );

  const noticeTotalPages = Math.max(1, Math.ceil(orderedNotices.length / PAGE_SIZE));
  const noticePage = Math.min(st.requestedPage, noticeTotalPages);
  const pagedNotices = useMemo(
    () => orderedNotices.slice((noticePage - 1) * PAGE_SIZE, noticePage * PAGE_SIZE),
    [noticePage, orderedNotices],
  );
  const isGroupedByDate = st.sort === "deadline";
  const noticeDateGroups = useMemo(
    () => (isGroupedByDate ? groupListNoticesByDate(orderedNotices, pagedNotices, today) : null),
    [isGroupedByDate, orderedNotices, pagedNotices, today],
  );

  const deptPastTotalPages = deptPastData?.pages ?? 1;
  const deptPastPage = deptPastData ? Math.min(deptPastData.page, deptPastTotalPages) : 1;
  const showingOnlyDeptPast =
    shouldLoadDeptPast && orderedNotices.length === 0 && deptPastItems.length > 0;

  const currentPage = showingOnlyDeptPast ? deptPastPage : noticePage;
  const totalPages = showingOnlyDeptPast ? deptPastTotalPages : noticeTotalPages;

  const scrollToResultsTop = useCallback(() => {
    const el = tabRowRef.current;
    if (!el) return;
    const offset = window.matchMedia("(min-width: 768px)").matches ? 16 : 64;
    window.scrollTo({
      top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - offset),
      behavior: "auto",
    });
  }, []);

  const isUpdatingList =
    (!st.isUpcoming && feed.isFetching && feed.isPlaceholderData) ||
    (!st.isUpcoming &&
      showingOnlyDeptPast &&
      deptPastRes.isFetching &&
      deptPastRes.isPlaceholderData);

  useLayoutEffect(() => {
    const el = listWrapRef.current;
    if (!el) return;
    if (isUpdatingList) {
      const h = Math.max(settledHeightRef.current, el.offsetHeight);
      if (h > 0) setLockedMinHeight(h);
    } else if (lockedMinHeight !== null) {
      setLockedMinHeight(null);
    } else {
      settledHeightRef.current = el.offsetHeight;
    }
  }, [isUpdatingList, lockedMinHeight, noticePage, deptPastPage, feed.data, deptPastRes.data]);

  if (st.redirecting) {
    return <ListPageSkeleton />;
  }

  const showPagination =
    !st.isUpcoming &&
    ((!feed.isPending && !(feed.isError && !feed.data) && pagedNotices.length > 0) ||
      showingOnlyDeptPast);

  return (
    <>
      <div className={PAGE_X}>
        <SearchBox
          value={st.searchInput}
          onChange={st.setSearchInput}
          onSubmit={st.submitSearch}
          onPick={handleSuggestPick}
          label="공지 검색"
          placeholder={SEARCH_PLACEHOLDER}
          clearSubmits={false}
          quickSearches={RECOMMENDED_SEARCHES}
        />
      </div>

      <div ref={tabRowRef} className={`mt-2 ${PAGE_X}`}>
        <TextTabs
          tabs={PURPOSE_TABS}
          value={st.purpose}
          onChange={st.setPurpose}
          label="분류"
        />
      </div>

      <div className={`flex min-h-11 flex-wrap items-center justify-between gap-x-3 gap-y-1 ${PAGE_X}`}>
        <SourceFilter
          scope={st.scope}
          department={st.scopeDepartment}
          student={me?.student ?? null}
          sources={sourcesRes.data}
          onChange={st.setScopeFilter}
        />
        <SortControl
          sort={st.sort}
          isSearching={false}
          isUpcoming={st.isUpcoming}
          onChange={st.setSort}
          onToggleUpcoming={st.toggleUpcoming}
        />
      </div>

      <div
        ref={listWrapRef}
        aria-busy={isUpdatingList}
        style={lockedMinHeight ? { minHeight: `${lockedMinHeight}px` } : undefined}
        className={`mt-1 flex flex-col gap-6 transition-opacity duration-150 motion-reduce:transition-none ${PAGE_X} ${
          isUpdatingList ? "opacity-45" : "opacity-100"
        }`}
      >
        <div className="flex flex-col gap-3">
          {st.isUpcoming ? (
            <UpcomingTabResults
              purpose={st.purpose}
              scope={st.scope}
              department={st.scopeDepartment}
              colleges={sourceColleges}
              needsDepartment={needsDepartment}
              student={me?.student}
            />
          ) : (
            <>
              {shouldLoadDeptPast &&
              orderedNotices.length === 0 &&
              deptPastRes.isPending &&
              !deptPastRes.data ? (
                <NoticeTabSkeleton grouped />
              ) : showingOnlyDeptPast ? null : (
                <NoticeTabResults
                  items={pagedNotices}
                  dateGroups={noticeDateGroups}
                  grouped={isGroupedByDate}
                  today={today}
                  query=""
                  selectedId={panel.noticeId}
                  isPending={feed.isPending}
                  isError={feed.isError && !feed.data}
                  needsDepartment={needsDepartment}
                  onRetry={() => feed.refetch()}
                  onOpen={panel.open}
                />
              )}

              {shouldLoadDeptPast && deptPastItems.length > 0 && (
                <section
                  aria-labelledby="source-past-notices"
                  className={orderedNotices.length > 0 ? "mt-4 flex flex-col" : "flex flex-col"}
                >
                  <div
                    className={`sticky top-14 z-20 -mx-5 bg-layer-basement px-5 md:top-0 md:-mx-10 md:px-10 ${PAST_SECTION_HEAD_PAD}`}
                  >
                    <h2 id="source-past-notices" className={PAST_SECTION_HEAD_ROW}>
                      <span className="text-fg-neutral-muted">지난 공지</span>
                      <span className="text-[13px] font-normal text-fg-neutral-subtle">
                        {deptPastTotal}
                      </span>
                    </h2>
                  </div>
                  <PastTabResults
                    items={deptPastItems}
                    query=""
                    canSearch
                    isPending={false}
                    isError={false}
                    onRetry={() => deptPastRes.refetch()}
                  />
                </section>
              )}
            </>
          )}
        </div>

        {showPagination && (
          <Pagination
            page={currentPage}
            totalPages={totalPages}
            hrefFor={(target) => st.hrefForPage(target)}
            onNavigate={scrollToResultsTop}
          />
        )}
      </div>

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

export default function ListPage() {
  return (
    <AppShell title="공지">
      <div className={`${PAGE} flex flex-col pb-8 pt-2 md:py-6`}>
        <h1
          className={`sr-only text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral md:not-sr-only md:mb-3 md:flex md:min-h-11 md:items-center ${PAGE_X}`}
        >
          공지
        </h1>
        <Suspense fallback={<ListPageSkeleton />}>
          <ListContent />
        </Suspense>
      </div>
    </AppShell>
  );
}
