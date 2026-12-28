"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { OriginalRow } from "@/features/notices/OriginalRow";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { upcomingBenefitLabel } from "@/features/notices/upcoming";
import type { PastNoticeItem } from "@/shared/api/types";
import { formatDotDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";

/** 전체 공지 > 지난 공지 탭 결과 */
export function PastTabResults({
  items,
  query,
  canSearch,
  isPending,
  isError,
  emptyAction,
  onRetry,
}: {
  items: PastNoticeItem[];
  query: string;
  canSearch: boolean;
  isPending: boolean;
  isError: boolean;
  emptyAction?: ReactNode;
  onRetry: () => void;
}) {
  if (canSearch && isPending) {
    return (
      <SkeletonGroup label="지난 공지 불러오는 중" className="divide-y divide-stroke-neutral-muted">
        {[1, 2, 3, 4, 5, 6].map((k) => (
          <div key={k} className="py-3.5">
            <div className="flex h-[21px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.long}`} />
            </div>
            <div className="flex h-[21px] items-center">
              <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
            </div>
            <div className="mt-1 flex h-[19px] items-center">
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
        title="지난 공지를 불러오지 못했어요"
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
        title={canSearch ? `'${query}' 지난 공지가 없어요` : "두 글자부터 찾을 수 있어요"}
        action={canSearch ? emptyAction : undefined}
      />
    );
  }

  return (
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
              label={`${item.title} (새 창)`}
              className="flex min-h-11 items-center justify-between gap-3 py-3.5"
              linkClassName="pressable group/past [[data-kbd]_&]:focus-visible:outline [[data-kbd]_&]:focus-visible:outline-2 [[data-kbd]_&]:focus-visible:outline-stroke-brand-solid"
              icon={
                <ArrowSquareOut
                  size={18}
                  aria-hidden
                  className="shrink-0 text-fg-neutral-subtle transition-colors duration-150 group-hover/past:text-fg-neutral"
                />
              }
            >
              <span className="min-w-0 flex-1">
                <span className="line-clamp-2 break-keep text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                  {item.title}
                </span>
                {meta.length > 0 && (
                  <span className="mt-1 block break-keep text-[13px] leading-[1.45] tracking-[-0.015em] text-fg-neutral-muted [overflow-wrap:anywhere] tnum">
                    <MetaLine parts={meta} />
                  </span>
                )}
              </span>
            </OriginalRow>
          </li>
        );
      })}
    </ul>
  );
}
