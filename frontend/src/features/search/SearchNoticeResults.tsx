"use client";

import { useMemo, useState } from "react";
import { NoticeTabResults } from "@/app/list/NoticeTabResults";
import { PurposeFilter } from "@/app/list/PurposeFilter";
import { SortControl } from "@/app/list/SortControl";
import { SourceFilter } from "@/app/list/SourceFilter";
import { orderListNotices, upcomingMatchesFilters } from "@/app/list/listParams";
import { StateMessage } from "@/features/notices/StateMessage";
import { UpcomingRow } from "@/features/notices/UpcomingRow";
import { UpcomingSheet } from "@/features/notices/UpcomingSheet";
import { UpcomingTimeline } from "@/features/notices/UpcomingTimeline";
import { upcomingMascots } from "@/features/notices/upcoming";
import { useUpcomingWatches } from "@/features/notices/useUpcomingWatches";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import type {
  NoticeScope,
  NoticeSourcesResponse,
  NoticeSummary,
  StudentProfile,
  UpcomingNoticeItem,
} from "@/shared/api/types";
import { PURPOSE_TABS } from "@/shared/lib/noticeParams";
import { Pagination } from "@/shared/ui/Pagination";
import type { SearchNoticeSort } from "./searchParams";

const PAGE_SIZE = 20;
const NONE: string[] = [];
const SUB_HEAD =
  "flex items-baseline gap-1.5 border-b border-stroke-neutral-muted pb-2 text-[15px] font-medium leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted";

/**
 * 찾기 > 공지 탭.
 * 공지 탭에서만 학과, 분류, 정렬, 예정 공지 거르기가 나오고,
 * 맞는 예정 공지는 맨 아래에 `예정 공지` 작은 제목으로 묶는다.
 */
export function SearchNoticeResults({
  notices,
  passingIds = NONE,
  upcoming,
  query,
  today,
  purpose,
  scope,
  department,
  sort,
  isUpcomingView,
  page,
  selectedNoticeId,
  student,
  sources,
  colleges,
  needsDepartment,
  isPending,
  isError,
  onSetPurpose,
  onSetScope,
  onSetSort,
  onToggleUpcoming,
  onOpenNotice,
  onRetry,
  hrefForPage,
  onNavigatePage,
}: {
  notices: NoticeSummary[];
  passingIds?: string[];
  upcoming: UpcomingNoticeItem[];
  query: string;
  today: string;
  purpose: string;
  scope: NoticeScope;
  department: string;
  sort: SearchNoticeSort;
  isUpcomingView: boolean;
  page: number;
  selectedNoticeId: string | null;
  student: StudentProfile | null;
  sources: NoticeSourcesResponse | undefined;
  colleges: Record<string, string[]>;
  needsDepartment: boolean;
  isPending: boolean;
  isError: boolean;
  onSetPurpose: (next: string) => void;
  onSetScope: (nextScope: NoticeScope, nextDepartment: string) => void;
  onSetSort: (nextSort: SearchNoticeSort) => void;
  onToggleUpcoming: () => void;
  onOpenNotice: (id: string) => void;
  onRetry: () => void;
  hrefForPage: (target: number) => string;
  onNavigatePage?: () => void;
}) {
  const [openedUpcoming, setOpenedUpcoming] = useState<UpcomingNoticeItem | null>(null);
  const watches = useUpcomingWatches();

  const orderedNotices = useMemo(() => {
    const isPassing = (n: NoticeSummary) => passingIds.includes(n.id);
    return [notices.filter((n) => !isPassing(n)), notices.filter(isPassing)].flatMap((group) =>
      orderListNotices(group, sort, true, today),
    );
  }, [notices, passingIds, sort, today]);
  const totalPages = Math.max(1, Math.ceil(orderedNotices.length / PAGE_SIZE));
  const currentPage = Math.min(Math.max(1, page), totalPages);
  const pagedNotices = useMemo(
    () => orderedNotices.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE),
    [currentPage, orderedNotices],
  );

  const filteredUpcoming = useMemo(
    () =>
      upcoming.filter((item) =>
        upcomingMatchesFilters(item, { purpose, scope, department, student, colleges }),
      ),
    [colleges, department, purpose, scope, student, upcoming],
  );
  const upcomingStills = useMemo(() => upcomingMascots(filteredUpcoming), [filteredUpcoming]);

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex min-h-11 flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <div className="flex flex-wrap items-center gap-1">
          <SourceFilter
            scope={scope}
            department={department}
            student={student}
            sources={sources}
            onChange={onSetScope}
          />
          <PurposeFilter options={PURPOSE_TABS} value={purpose} onChange={onSetPurpose} />
        </div>
        <SortControl
          sort={sort}
          isSearching
          isUpcoming={isUpcomingView}
          onChange={onSetSort}
          onToggleUpcoming={onToggleUpcoming}
        />
      </div>

      {isUpcomingView ? (
        filteredUpcoming.length === 0 ? (
          <StateMessage kind="empty" title={`${query} 예정 공지가 없어요`} />
        ) : (
          <UpcomingTimeline
            items={filteredUpcoming}
            student={student}
            isWatched={watches.isWatched}
            onSelect={setOpenedUpcoming}
            onToggleWatch={watches.toggle}
          />
        )
      ) : (
        <div className="flex flex-col gap-6">
          {(isPending || isError || needsDepartment || pagedNotices.length > 0 || filteredUpcoming.length === 0) && (
            <NoticeTabResults
              items={pagedNotices}
              dateGroups={null}
              grouped={false}
              today={today}
              query={query}
              selectedId={selectedNoticeId}
              isPending={isPending}
              isError={isError}
              needsDepartment={needsDepartment}
              onRetry={onRetry}
              onOpen={onOpenNotice}
            />
          )}

          {!isPending && !isError && pagedNotices.length > 0 && totalPages > 1 && (
            <Pagination
              page={currentPage}
              totalPages={totalPages}
              hrefFor={hrefForPage}
              onNavigate={onNavigatePage}
            />
          )}

          {!isPending && !isError && !needsDepartment && filteredUpcoming.length > 0 && (
            <section aria-labelledby="search-upcoming-head" className="flex flex-col pt-2">
              <h2 id="search-upcoming-head" className={SUB_HEAD}>
                예정 공지
              </h2>
              <ul className="divide-y divide-stroke-neutral-muted">
                {filteredUpcoming.map((item) => {
                  const still = upcomingStills.get(item.id);
                  if (!still) return null;
                  return (
                    <li key={item.id} className="min-w-0 py-1">
                      <UpcomingRow
                        item={item}
                        still={still}
                        showWhen
                        watched={watches.isWatched(item.id)}
                        onSelect={setOpenedUpcoming}
                        onToggleWatch={watches.toggle}
                      />
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
        </div>
      )}

      <UpcomingSheet
        item={openedUpcoming}
        watched={openedUpcoming ? watches.isWatched(openedUpcoming.id) : false}
        onToggleWatch={watches.toggle}
        onClose={() => setOpenedUpcoming(null)}
      />
      <HomeScreenGuide open={watches.guide} onClose={watches.closeGuide} />
    </div>
  );
}
