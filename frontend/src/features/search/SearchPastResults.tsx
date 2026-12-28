"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { OriginalRow } from "@/features/notices/OriginalRow";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { upcomingBenefitLabel } from "@/features/notices/upcoming";
import type { PastNoticeItem } from "@/shared/api/types";
import { formatDotDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { Pagination } from "@/shared/ui/Pagination";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";

/** 찾기 > 과거 공지 탭 결과 */
export function SearchPastResults({
  items,
  query,
  canSearch,
  page,
  totalPages,
  isPending,
  isError,
  hrefForPage,
  onNavigatePage,
  onRetry,
}: {
  items: PastNoticeItem[];
  query: string;
  canSearch: boolean;
  page: number;
  totalPages: number;
  isPending: boolean;
  isError: boolean;
  hrefForPage: (target: number) => string;
  onNavigatePage?: () => void;
  onRetry: () => void;
}) {
  if (canSearch && isPending) {
    return (
      <SkeletonGroup label="과거 공지 불러오는 중" className="divide-y divide-stroke-neutral-muted">
        {[1, 2, 3, 4, 5, 6].map((k) => (
          <div key={k} className="py-3">
            <div className="flex h-[20px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.long}`} />
            </div>
            <div className="mt-1 flex h-[18px] items-center">
              <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
            </div>
          </div>
        ))}
      </SkeletonGroup>
    );
  }

  if (canSearch && isError) {
    return (
      <StateMessage
        kind="error"
        title="과거 공지를 불러오지 못했어요"
        action={
          <button type="button" className={`${STATE_BUTTON} pressable`} onClick={onRetry}>
            다시 시도
          </button>
        }
      />
    );
  }

  if (items.length === 0) {
    return (
      <StateMessage
        kind="empty"
        title={canSearch ? `${query} 과거 공지가 없어요` : "두 글자부터 찾을 수 있어요"}
      />
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <ul className="divide-y divide-stroke-neutral-muted">
        {items.map((item) => {
          const benefit = upcomingBenefitLabel(item.benefit_text, true);
          const meta = [
            item.department,
            item.posted_at ? formatDotDate(item.posted_at) : "",
            benefit,
          ].filter(Boolean);
          return (
            <li key={item.id}>
              <OriginalRow
                href={item.source_url}
                className="flex min-h-[52px] items-center justify-between gap-3 py-3"
                linkClassName="pressable group/past [[data-kbd]_&]:focus-visible:outline [[data-kbd]_&]:focus-visible:outline-2 [[data-kbd]_&]:focus-visible:outline-stroke-brand-solid"
                icon={
                  <>
                    <span className="sr-only"> (새 창)</span>
                    <ArrowSquareOut
                      size={18}
                      aria-hidden
                      className="shrink-0 text-fg-neutral-subtle transition-colors duration-150 group-hover/past:text-fg-neutral"
                    />
                  </>
                }
              >
                <span className="min-w-0 flex-1">
                  <span className="line-clamp-2 break-keep text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                    {item.title}
                  </span>
                  {meta.length > 0 && (
                    <span className="mt-0.5 block break-keep text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted [overflow-wrap:anywhere] tnum">
                      <MetaLine parts={meta} />
                    </span>
                  )}
                </span>
              </OriginalRow>
            </li>
          );
        })}
      </ul>

      {totalPages > 1 && (
        <Pagination page={page} totalPages={totalPages} hrefFor={hrefForPage} onNavigate={onNavigatePage} />
      )}
    </div>
  );
}
