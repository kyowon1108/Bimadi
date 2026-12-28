"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import {
  formatRelativePosted,
  groupedDueFacts,
  hasNoticeDeadline,
  noticeFacts,
} from "@/features/notices/noticeFacts";
import { NoticeRow, NoticeRowSkeleton } from "@/features/notices/NoticeRow";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import type { NoticeSummary } from "@/shared/api/types";
import { isUrgent } from "@/shared/lib/format";
import type { MetaPart } from "@/shared/ui/MetaLine";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { isClosedOnDate, type NoticeDateGroup } from "./dateGroups";

// 데스크톱에서 두 칸으로 나뉠 때 둘째 줄 맨 위에도 선이 없어야 한다(홈과 같은 규칙).
const ROWS = "lg:grid lg:grid-cols-2 lg:gap-x-14 lg:[&>*:nth-child(2)]:border-t-0";
const DATE_GROUP_LIST = "flex flex-col gap-7";
const DATE_GROUP_HEAD_PAD = "pt-2 md:pt-3";
const DATE_GROUP_HEAD_ROW =
  "flex items-baseline gap-1.5 border-b border-stroke-neutral-muted pb-2 text-[15px] font-bold leading-[1.4] tracking-[-0.015em] tnum";
const SKELETON_GROUP_ROWS = [
  [1, 2, 3],
  [4, 5, 6],
] as const;

export function NoticeTabSkeleton({ grouped = false }: { grouped?: boolean }) {
  if (grouped) {
    return (
      <SkeletonGroup label="공지 불러오는 중" className={DATE_GROUP_LIST}>
        {SKELETON_GROUP_ROWS.map((rows, groupIdx) => (
          <div key={groupIdx} className="flex flex-col">
            <div className={DATE_GROUP_HEAD_PAD}>
              <div className="flex items-center border-b border-stroke-neutral-muted pb-2">
                <div className="flex h-[21px] w-40 items-center">
                  <Skeleton className={`h-4 ${SKELETON_W.short}`} />
                </div>
              </div>
            </div>
            <div className={ROWS}>
              {rows.map((k) => (
                <NoticeRowSkeleton key={k} thumb />
              ))}
            </div>
          </div>
        ))}
      </SkeletonGroup>
    );
  }

  return (
    <SkeletonGroup label="공지 불러오는 중" className={ROWS}>
      {[1, 2, 3, 4, 5, 6].map((k) => (
        <NoticeRowSkeleton key={k} thumb />
      ))}
    </SkeletonGroup>
  );
}

function headingLabelTone(group: NoticeDateGroup): string {
  if (group.kind !== "dated") return "text-fg-neutral-muted";
  return isUrgent(group.dday, false) ? "text-fg-critical" : "text-fg-neutral";
}

function noteForGroupedNotice(
  notice: NoticeSummary,
  group: NoticeDateGroup,
  today: string,
): MetaPart[] {
  if (group.kind === "dated") {
    const { dueName, dueStart, dueTime, dueMore } = groupedDueFacts(notice);
    // 마감 이름과 남은 개수는 한 덩어리다(`졸업연기 취소 외 1개`)
    return [dueTime, dueStart, [dueName, dueMore].filter(Boolean).join(" ")];
  }

  if (group.kind === "closed") {
    return hasNoticeDeadline(notice) ? [noticeFacts(notice).due] : [];
  }

  return [formatRelativePosted(notice.posted_at, today)];
}

function noteForFlatNotice(notice: NoticeSummary, today: string): MetaPart[] {
  if (hasNoticeDeadline(notice)) {
    const isMulti = notice.open_deadline_count > 1 || notice.deadline_count > 1;
    if (!isMulti) return [];
    const { dueName, dueMore } = groupedDueFacts(notice);
    const customName = dueName && dueName !== "신청 마감" ? dueName : "";
    return [[customName, dueMore].filter(Boolean).join(" ")];
  }
  return [formatRelativePosted(notice.posted_at, today)];
}

/** 공지 목록 결과 */
export function NoticeTabResults({
  items,
  dateGroups,
  grouped = false,
  today,
  query,
  selectedId,
  isPending,
  isError,
  needsDepartment,
  emptyAction,
  onRetry,
  onOpen,
}: {
  items: NoticeSummary[];
  /** 마감순과 비검색일 때만 날짜별 묶음을 받는다. 최신순과 검색 중에는 null. */
  dateGroups?: NoticeDateGroup[] | null;
  grouped?: boolean;
  today: string;
  query: string;
  selectedId?: string | null;
  isPending: boolean;
  isError: boolean;
  /** 우리 학과로 걸렀는데 학과를 고르지 않았다. */
  needsDepartment: boolean;
  emptyAction?: ReactNode;
  onRetry: () => void;
  onOpen: (id: string) => void;
}) {
  if (isPending) {
    return <NoticeTabSkeleton grouped={grouped} />;
  }

  if (isError) {
    return (
      <StateMessage
        kind="error"
        title="공지를 불러오지 못했어요"
        action={
          <button type="button" className={`${STATE_BUTTON} pressable`} onClick={onRetry}>
            다시 시도
          </button>
        }
      />
    );
  }

  if (needsDepartment) {
    return (
      <StateMessage
        kind="empty"
        title="아직 학과를 고르지 않았어요"
        action={
          <Link href="/me/" className={`${STATE_BUTTON} pressable`}>
            학과 고르기
          </Link>
        }
      />
    );
  }

  if (items.length === 0) {
    return (
      <StateMessage
        kind="empty"
        title={query ? `'${query}' 공지가 없어요` : "아직 올라온 공지가 없어요"}
        action={query ? emptyAction : undefined}
      />
    );
  }

  if (dateGroups && dateGroups.length > 0) {
    return (
      <div className={DATE_GROUP_LIST}>
        {dateGroups.map((group) => {
          const headingId = `notice-group-${group.key}`;
          return (
            <section key={group.key} aria-labelledby={headingId} className="flex flex-col">
              <div
                className={`sticky top-14 z-20 -mx-5 bg-layer-basement px-5 md:top-0 md:-mx-10 md:px-10 ${DATE_GROUP_HEAD_PAD}`}
              >
                <h2 id={headingId} className={DATE_GROUP_HEAD_ROW}>
                  <span className={headingLabelTone(group)}>{group.label}</span>
                  <span className="text-[13px] font-normal text-fg-neutral-subtle">
                    {group.total}
                  </span>
                </h2>
              </div>
              <div className={ROWS}>
                {group.items.map((n) => {
                  const rowNotice =
                    group.kind === "closed" && !n.is_closed ? { ...n, is_closed: true } : n;
                  return (
                    <NoticeRow
                      key={n.id}
                      notice={rowNotice}
                      thumb
                      due={false}
                      note={noteForGroupedNotice(rowNotice, group, today)}
                      selected={selectedId === n.id}
                      onOpen={onOpen}
                    />
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    );
  }

  return (
    <div className={ROWS}>
      {items.map((n) => {
        const rowNotice = isClosedOnDate(n, today) && !n.is_closed ? { ...n, is_closed: true } : n;
        return (
          <NoticeRow
            key={n.id}
            notice={rowNotice}
            thumb
            due
            note={noteForFlatNotice(rowNotice, today)}
            selected={selectedId === n.id}
            onOpen={onOpen}
          />
        );
      })}
    </div>
  );
}
