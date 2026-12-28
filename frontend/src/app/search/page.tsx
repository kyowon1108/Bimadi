"use client";

import { CaretLeft } from "@phosphor-icons/react";
import { useRouter } from "next/navigation";
import { Suspense, useCallback, useEffect } from "react";
import { CorrectedBar } from "@/app/list/CorrectedBar";
import { NoticeTabSkeleton } from "@/app/list/NoticeTabResults";
import { useSeoulToday } from "@/app/list/useSeoulToday";
import { NoticeDetailPanel } from "@/features/notices/NoticeDetailPanel";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { questionHref } from "@/features/questions/questionLinks";
import { SearchAskResults, SearchAskSkeleton } from "@/features/search/SearchAskResults";
import { SearchBox } from "@/features/search/SearchBox";
import { SearchLanding, SearchZeroResults } from "@/features/search/SearchEmptyAndLanding";
import { SearchNoticeResults } from "@/features/search/SearchNoticeResults";
import { SearchPastResults } from "@/features/search/SearchPastResults";
import { SearchTabBar, SearchTabBarPending } from "@/features/search/SearchTabBar";
import { StaticSearchBox } from "@/features/search/StaticSearchBox";
import { useSearchData } from "@/features/search/useSearchData";
import { useSearchScreen } from "@/features/search/useSearchScreen";
import { ApiError } from "@/shared/api/client";
import type { SuggestItem } from "@/shared/api/types";
import { replaceAddress } from "@/shared/lib/addressOnly";
import { useSmartBack } from "@/shared/lib/navOrigin";
import { useNoticePanel } from "@/shared/lib/useNoticePanel";
import { usePageTitle } from "@/shared/lib/usePageTitle";
import { AppShell, TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { SidePanel } from "@/shared/ui/SidePanel";

const SEARCH_PLACEHOLDER = "장학금, 휴학, 재수강";

function SearchPageFallback() {
  return (
    <div className={PAGE_X}>
      <div className="flex items-center gap-1.5 py-1.5 md:py-0">
        <span className={`-ml-2.5 md:hidden ${TOP_BAR_ICON_BUTTON}`} aria-hidden>
          <CaretLeft size={24} />
        </span>
        <div className="min-w-0 flex-1">
          <StaticSearchBox placeholder={SEARCH_PLACEHOLDER} />
        </div>
      </div>
    </div>
  );
}

function SearchContent() {
  const router = useRouter();
  const goBack = useSmartBack("/");
  const today = useSeoulToday();
  const sc = useSearchScreen();
  const sd = useSearchData(sc);

  usePageTitle(sc.q ? `${sc.q} 검색` : "검색");

  const panel = useNoticePanel({ items: sd.activeNotices, basePath: "/search/" });
  useEffect(() => {
    sc.detachHistoryRef.current = panel.detachHistory;
  }, [panel.detachHistory, sc.detachHistoryRef]);

  const handleSuggestPick = useCallback(
    (item: SuggestItem) => {
      if (item.kind === "question" && item.id) {
        router.push(questionHref(item.id));
        return;
      }
      if (item.kind === "notice" && item.id) {
        if (window.matchMedia("(min-width: 1280px)").matches) panel.open(item.id);
        else router.push(`/notice/?id=${encodeURIComponent(item.id)}`);
        return;
      }
      sc.submitQuery(item.text);
    },
    [panel, router, sc],
  );

  const tabs = [
    { id: "notice" as const, label: "공지", count: sd.tabCounts.notice },
    { id: "ask" as const, label: "질문", count: sd.tabCounts.ask },
    { id: "past" as const, label: "과거 공지", count: sd.tabCounts.past },
  ];

  const corrected = !sc.exact && sd.data?.corrected ? sd.data.corrected.trim() : "";
  const pastView = sd.needsPastPage ? sd.pastPageRes.data : sd.data?.past;
  const scrollToTop = useCallback(() => window.scrollTo({ top: 0, behavior: "auto" }), []);

  return (
    <>
      <div
        className={`sticky top-0 z-30 flex items-center gap-1.5 bg-layer-basement py-1.5 md:static md:bg-transparent md:py-0 ${PAGE_X}`}
      >
        <button
          type="button"
          onClick={goBack}
          aria-label="뒤로가기"
          className={`-ml-2.5 md:hidden ${TOP_BAR_ICON_BUTTON}`}
        >
          <CaretLeft size={24} aria-hidden />
        </button>
        <SearchBox
          value={sc.input}
          onChange={sc.setInput}
          onSubmit={sc.submitQuery}
          onPick={handleSuggestPick}
          label="검색"
          placeholder={SEARCH_PLACEHOLDER}
          autoFocus={!sc.q}
          clearSubmits={false}
          className="min-w-0 flex-1"
        />
      </div>

      {!sc.q ? (
        <div className={`mt-2 ${PAGE_X}`}>
          <SearchLanding onSelectWord={sc.submitQuery} />
        </div>
      ) : sd.unified.isPending && !sd.data ? (
        <>
          <div className={`mt-1 ${PAGE_X}`}>
            <SearchTabBarPending tabs={tabs} activeTab={sc.explicitTab ?? "notice"} />
          </div>
          <div className={`mt-2 ${PAGE_X}`}>
            {sc.explicitTab === "ask" ? <SearchAskSkeleton /> : <NoticeTabSkeleton />}
          </div>
        </>
      ) : sd.unified.isError && !sd.data ? (
        <div className={`mt-4 ${PAGE_X}`}>
          {sd.unified.error instanceof ApiError && sd.unified.error.status === 422 ? (
            <StateMessage
              kind="empty"
              title="검색어는 100자 이하로 입력해 주세요"
              action={
                <button
                  type="button"
                  className={`${STATE_BUTTON} pressable`}
                  onClick={() => replaceAddress("/search/")}
                >
                  검색어 지우기
                </button>
              }
            />
          ) : (
            <StateMessage
              kind="error"
              title="검색 결과를 불러오지 못했어요"
              action={
                <button
                  type="button"
                  className={`${STATE_BUTTON} pressable`}
                  onClick={() => sd.unified.refetch()}
                >
                  다시 시도
                </button>
              }
            />
          )}
        </div>
      ) : sd.data && sd.tabCounts.total === 0 ? (
        <div className={PAGE_X}>
          <SearchZeroResults query={sc.q} onSelectWord={sc.submitQuery} />
        </div>
      ) : (
        <>
          <div className={`mt-1 ${PAGE_X}`}>
            <SearchTabBar
              tabs={tabs}
              activeTab={sd.activeTab}
              hrefForTab={sc.hrefForTab}
              onSelect={() => panel.detachHistory()}
            />
          </div>

          <div className={`mt-2 flex flex-col gap-3 ${PAGE_X}`}>
            {corrected && (
              <CorrectedBar corrected={corrected} originalQuery={sc.q} onExact={sc.enableExact} />
            )}

            {sd.activeTab === "notice" && (
              <SearchNoticeResults
                notices={sd.activeNotices}
                passingIds={sd.data?.passing_ids}
                upcoming={sd.filteredUpcoming}
                query={sc.q}
                today={today}
                purpose={sc.purpose}
                scope={sc.scope}
                department={sc.department}
                sort={sc.sort}
                isUpcomingView={sc.isUpcomingView}
                page={sc.page}
                selectedNoticeId={panel.noticeId}
                student={sd.me?.student ?? null}
                sources={sd.sources}
                colleges={sd.sourceColleges}
                needsDepartment={sd.needsDepartment}
                isPending={sd.needsCustomNotices ? sd.filteredFeed.isPending : sd.unified.isPending}
                isError={
                  sd.needsCustomNotices
                    ? sd.filteredFeed.isError && !sd.filteredFeed.data
                    : sd.unified.isError && !sd.data
                }
                onSetPurpose={sc.setPurpose}
                onSetScope={sc.setScope}
                onSetSort={sc.setSort}
                onToggleUpcoming={sc.toggleUpcoming}
                onOpenNotice={panel.open}
                onRetry={() =>
                  sd.needsCustomNotices ? sd.filteredFeed.refetch() : sd.unified.refetch()
                }
                hrefForPage={(target) => sc.hrefForPage("notice", target)}
                onNavigatePage={scrollToTop}
              />
            )}

            {sd.activeTab === "ask" && (
              <SearchAskResults
                situations={sd.data?.situations ?? []}
                questions={sd.data?.questions ?? []}
                query={sc.q}
                isPending={sd.unified.isPending}
                isError={sd.unified.isError && !sd.data}
                onRetry={() => sd.unified.refetch()}
              />
            )}

            {sd.activeTab === "past" && (
              <SearchPastResults
                items={pastView?.items ?? []}
                query={sc.q}
                canSearch={sd.canSearchPast}
                page={pastView?.page ?? 1}
                totalPages={pastView?.pages ?? 1}
                isPending={sd.needsPastPage ? sd.pastPageRes.isPending : sd.unified.isPending}
                isError={
                  sd.needsPastPage
                    ? sd.pastPageRes.isError && !sd.pastPageRes.data
                    : sd.unified.isError && !sd.data
                }
                hrefForPage={(target) => sc.hrefForPage("past", target)}
                onNavigatePage={scrollToTop}
                onRetry={() =>
                  sd.needsPastPage ? sd.pastPageRes.refetch() : sd.unified.refetch()
                }
              />
            )}
          </div>
        </>
      )}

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

export default function SearchPage() {
  return (
    <AppShell hideMobileHeader hideMobileNav>
      <div className={`${PAGE} flex flex-col pb-8 md:py-6`}>
        <h1 className="sr-only">검색</h1>
        <Suspense fallback={<SearchPageFallback />}>
          <SearchContent />
        </Suspense>
      </div>
    </AppShell>
  );
}
