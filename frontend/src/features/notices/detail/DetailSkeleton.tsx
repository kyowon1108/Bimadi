"use client";

import { ArrowsOutSimple, X } from "@phosphor-icons/react";
import Link from "next/link";
import type { NoticeSummary } from "@/shared/api/types";
import { formatPosted } from "@/shared/lib/format";
import { TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { NoticeThumb } from "../NoticeCover";
import { factsCardSurface, NoticeFactsSkeleton } from "../NoticeFacts";
import { sourceName, stillFor } from "../sources";
import { COVER_STAGE_HEIGHT, hasPosterStage, PRESS_MOTION } from "./detailHelpers";

const STANDALONE_ACTION_BAR =
  "keep-bottom fixed inset-x-0 bottom-0 z-30 border-t border-[var(--edge-card)] bg-[color-mix(in_srgb,var(--color-bg-layer-basement)_94%,transparent)] px-4 pb-[calc(12px+var(--safe-bottom))] pt-3 backdrop-blur-md md:sticky md:inset-x-auto md:bottom-4 md:mx-0 md:rounded-[12px] md:border md:bg-layer-default md:p-2 md:shadow-[var(--shadow-floating)] lg:hidden";
const DRAWER_ACTION_BAR =
  "sticky bottom-0 z-20 mt-auto border-t border-stroke-neutral-muted bg-layer-default px-4 py-3 pb-[calc(12px+var(--safe-bottom))]";

function ActionRowSkeleton() {
  return (
    <div className="flex items-center gap-2">
      <Skeleton className="h-12 w-12 shrink-0 !rounded-[8px]" />
      <Skeleton className="h-12 flex-1 !rounded-[8px]" />
    </div>
  );
}

function BodyPanelSkeleton({ inDrawer }: { inDrawer: boolean }) {
  return (
    <div className={`flex flex-col gap-2.5 ${factsCardSurface(inDrawer)}`}>
      <div className="flex h-[20px] w-32 items-center">
        <Skeleton className={`h-4 ${SKELETON_W.short}`} />
      </div>
      <div className="flex h-[22px] items-center">
        <Skeleton className={`h-4 ${SKELETON_W.long}`} />
      </div>
      <div className="flex h-[22px] items-center">
        <Skeleton className={`h-4 ${SKELETON_W.mid}`} />
      </div>
      <div className="flex h-[22px] items-center">
        <Skeleton className={`h-4 ${SKELETON_W.short}`} />
      </div>
    </div>
  );
}

/** 공지 상세 불러오는 화면 (단독 화면과 목록 옆 창 모두 지원) */
export function DetailSkeleton({
  noticeId,
  standalone,
  preview,
  closing,
  onClose,
}: {
  noticeId: string;
  standalone: boolean;
  preview?: NoticeSummary | null;
  closing?: boolean;
  onClose?: () => void;
}) {
  const fullPageHref = `/notice/?id=${encodeURIComponent(noticeId)}`;

  if (!standalone) {
    return (
      <div
        data-panel-closing={closing ? "true" : undefined}
        className="flex min-h-full flex-col bg-layer-default"
      >
        {onClose && (
          <div className="sticky top-0 z-20 flex h-14 items-center justify-between gap-2 bg-[color-mix(in_srgb,var(--color-bg-layer-default)_94%,transparent)] px-4 backdrop-blur-md">
            <Link
              href={fullPageHref}
              className={`-ml-2 inline-flex h-11 items-center gap-1.5 rounded-[8px] px-2.5 text-[13px] font-semibold text-fg-neutral-muted hover:bg-layer-fill hover:text-fg-neutral ${PRESS_MOTION}`}
            >
              <ArrowsOutSimple size={16} aria-hidden />
              <span>크게 보기</span>
            </Link>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              title="닫기"
              className={`-mr-2.5 ${TOP_BAR_ICON_BUTTON}`}
            >
              <X size={24} aria-hidden />
            </button>
          </div>
        )}
        <div className="flex flex-1 flex-col gap-3 px-4 pb-4 pt-1">
          {preview ? (
            <div className="flex items-start gap-3.5">
              <NoticeThumb notice={preview} className="h-[84px] w-[67px]" />
              <div className="min-w-0 flex-1 pt-0.5">
                <h2 className="text-balance text-[20px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral">
                  {preview.title}
                </h2>
                <p className="mt-0.5 flex h-[32px] items-center truncate text-[13px] leading-[18px] text-fg-neutral-muted">
                  <span className="relative truncate tnum">
                    <MetaLine
                      parts={[sourceName(preview), preview.posted_at && formatPosted(preview.posted_at)]}
                      oneLine
                    />
                  </span>
                </p>
              </div>
            </div>
          ) : null}

          <SkeletonGroup label="공지 불러오는 중" className="flex flex-col gap-3">
            {!preview && (
              <div className="flex items-start gap-3.5">
                <Skeleton className="h-[84px] w-[67px] shrink-0 !rounded-[6px]" />
                <div className="min-w-0 flex-1 pt-0.5">
                  <div className="flex h-[27px] items-center">
                    <Skeleton className={`h-6 ${SKELETON_W.long}`} />
                  </div>
                  <div className="flex h-[27px] items-center">
                    <Skeleton className={`h-6 ${SKELETON_W.mid}`} />
                  </div>
                  <div className="mt-0.5 flex h-[32px] items-center">
                    <Skeleton className={`h-3.5 ${SKELETON_W.short}`} />
                  </div>
                </div>
              </div>
            )}
            <div className="flex h-[32px] items-center">
              <Skeleton className={`h-7 ${SKELETON_W.short} max-w-[160px]`} />
            </div>
            <NoticeFactsSkeleton inDrawer />
            <BodyPanelSkeleton inDrawer />
          </SkeletonGroup>
        </div>
        <SkeletonGroup className={DRAWER_ACTION_BAR}>
          <ActionRowSkeleton />
        </SkeletonGroup>
      </div>
    );
  }

  const usePosterStage = hasPosterStage(preview);
  const previewStill = preview ? stillFor(preview) : null;

  const leftBody = (
    <div className="flex flex-col gap-3 md:gap-4">
      <div>
        <div className="flex h-[32px] items-center">
          <Skeleton className={`h-7 ${SKELETON_W.long}`} />
        </div>
        <div className="flex h-[32px] items-center">
          <Skeleton className={`h-7 ${SKELETON_W.mid}`} />
        </div>
        <div className="mt-0.5 flex h-[32px] w-56 items-center">
          <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
        </div>
      </div>
      <div className="flex h-[32px] items-center lg:hidden">
        <Skeleton className={`h-7 ${SKELETON_W.short} max-w-[160px]`} />
      </div>
      <NoticeFactsSkeleton inDrawer={false} />
      <BodyPanelSkeleton inDrawer={false} />
    </div>
  );

  const rightBox = (
    <div className="hidden lg:sticky lg:top-6 lg:block">
      <div className="panel flex flex-col gap-4 p-5">
        <div className="flex flex-col gap-2">
          <div className="flex items-center">
            <Skeleton className="h-6 w-14" />
          </div>
          <div className="flex h-[27px] items-center">
            <Skeleton className={`h-6 ${SKELETON_W.mid}`} />
          </div>
        </div>
        <div className="border-t border-stroke-neutral-muted pt-4">
          <ActionRowSkeleton />
        </div>
      </div>
    </div>
  );

  if (!usePosterStage && previewStill) {
    return (
      <div className="flex flex-col gap-6">
        <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start lg:gap-8 xl:grid-cols-[minmax(0,1fr)_360px]">
          <div className="flex min-w-0 flex-col gap-4">
            <div
              data-detail-cover="skeleton"
              data-detail-cover-id={noticeId}
              style={{ backgroundColor: previewStill.backdrop }}
              className={`cover -mx-5 md:mx-0 md:rounded-[12px] ${COVER_STAGE_HEIGHT.standaloneCover}`}
            />
            <SkeletonGroup label="공지 불러오는 중">{leftBody}</SkeletonGroup>
          </div>
          <SkeletonGroup className="hidden lg:block">{rightBox}</SkeletonGroup>
        </div>
        <SkeletonGroup className={STANDALONE_ACTION_BAR}>
          <ActionRowSkeleton />
        </SkeletonGroup>
      </div>
    );
  }

  return (
    <SkeletonGroup label="공지 불러오는 중" className="flex flex-col gap-6">
      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start lg:gap-8 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex min-w-0 flex-col gap-4">
          {usePosterStage ? (
            <div
              className={`-mx-5 flex items-center justify-center bg-layer-fill py-4 md:mx-0 md:rounded-[12px] md:py-8 ${COVER_STAGE_HEIGHT.standalonePoster}`}
            >
              <div data-detail-cover="skeleton" data-detail-cover-id={noticeId}>
                <Skeleton className="aspect-[5/7] h-[min(248px,36dvh)] w-auto max-w-[min(100%,260px)] !rounded-[8px] md:h-[420px] md:max-w-[300px]" />
              </div>
            </div>
          ) : (
            <div data-detail-cover="skeleton" data-detail-cover-id={noticeId}>
              <Skeleton
                className={`-mx-5 w-[calc(100%+2.5rem)] !rounded-none md:mx-0 md:w-full md:!rounded-[12px] ${COVER_STAGE_HEIGHT.standaloneCover}`}
              />
            </div>
          )}
          {leftBody}
        </div>
        {rightBox}
      </div>
      <div className={STANDALONE_ACTION_BAR}>
        <ActionRowSkeleton />
      </div>
    </SkeletonGroup>
  );
}
