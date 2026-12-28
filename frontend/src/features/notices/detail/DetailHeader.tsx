"use client";

import { ArrowSquareOut, ArrowsOutSimple, ShareNetwork, X } from "@phosphor-icons/react";
import Link from "next/link";
import type { RefObject } from "react";
import type { NoticeDetail } from "@/shared/api/types";
import { formatPosted } from "@/shared/lib/format";
import { TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { MetaLine } from "@/shared/ui/MetaLine";
import { NoticeThumb } from "../NoticeCover";
import { sourceName } from "../sources";
import {
  hasSeparateApplyUrl,
  type ImageWithPosterFlag,
  PRESS_MOTION,
} from "./detailHelpers";
import { cardTitle } from "../noticeFacts";

export interface NoticeDetailHeaderState {
  title: string;
  titleHiddenAbove: boolean;
  onShare: () => void;
}

/** 상단바 오른쪽 공유 단추 */
export function DetailTopActions({ onShare }: { onShare: () => void }) {
  return (
    <button
      type="button"
      onClick={onShare}
      aria-label="공유"
      title="공유"
      className={TOP_BAR_ICON_BUTTON}
    >
      <ShareNetwork size={22} aria-hidden />
    </button>
  );
}

/** 목록 옆 창(SidePanel) 상단 고정 막대 */
export function DrawerTopBar({
  detail,
  fullPageHref,
  titleHiddenAbove,
  onShare,
  onClose,
}: {
  detail: NoticeDetail;
  fullPageHref: string;
  titleHiddenAbove: boolean;
  onShare: () => void;
  onClose: () => void;
}) {
  return (
    <div className="sticky top-0 z-20 flex h-14 items-center justify-between gap-2 bg-layer-default supports-[color:color-mix(in_srgb,red,red)]:bg-[color-mix(in_srgb,var(--color-bg-layer-default)_94%,transparent)] px-4 backdrop-blur-md">
      <div className="min-w-0 flex-1">
        {titleHiddenAbove ? (
          <div className="flex min-w-0 items-center gap-2">
            <NoticeThumb notice={detail} className="h-7 w-[22px] !rounded-[6px]" />
            <span className="min-w-0 flex-1 truncate text-[15px] font-bold leading-[20px] tracking-[-0.015em] text-fg-neutral">
              {detail.title}
            </span>
          </div>
        ) : (
          <Link
            href={fullPageHref}
            className={`-ml-2 inline-flex h-11 items-center gap-1.5 rounded-[8px] px-2.5 text-[13px] font-semibold text-fg-neutral-muted hover:bg-layer-fill hover:text-fg-neutral ${PRESS_MOTION}`}
          >
            <ArrowsOutSimple size={16} aria-hidden />
            <span>크게 보기</span>
          </Link>
        )}
      </div>
      <div className="-mr-2.5 flex shrink-0 items-center gap-0.5">
        {titleHiddenAbove && (
          <Link
            href={fullPageHref}
            aria-label="크게 보기"
            title="크게 보기"
            className={TOP_BAR_ICON_BUTTON}
          >
            <ArrowsOutSimple size={20} aria-hidden />
          </Link>
        )}
        <DetailTopActions onShare={onShare} />
        <button
          type="button"
          onClick={onClose}
          aria-label="닫기"
          title="닫기"
          className={TOP_BAR_ICON_BUTTON}
        >
          <X size={24} aria-hidden />
        </button>
      </div>
    </div>
  );
}

/** 공지 제목과 올린 곳·올린 날(원문 링크) 머리 영역 */
export function DetailTitleHeader({
  detail,
  inDrawer,
  titleRef,
  onZoom,
}: {
  detail: NoticeDetail;
  inDrawer: boolean;
  titleRef: RefObject<HTMLHeadingElement | null>;
  onZoom: (url: string, alt: string) => void;
}) {
  const Title = inDrawer ? "h2" : "h1";
  const srcName = sourceName(detail);
  const drawerPosterImage = inDrawer
    ? (detail.images as ImageWithPosterFlag[]).find((img) => img.is_poster === true) ?? null
    : null;

  const sourceParts = [srcName, detail.posted_at && `${formatPosted(detail.posted_at)}${detail.is_edited ? " (수정됨)" : ""}`];
  const showSourceLink = hasSeparateApplyUrl(detail) && Boolean(detail.source_url);

  const sourceLine = (
    <div className="mt-0.5 flex min-h-[32px] flex-wrap items-center gap-x-2 text-[13px] leading-[18px] text-fg-neutral-muted tnum">
      <span className="relative min-w-0 truncate">
        <MetaLine parts={sourceParts} oneLine />
      </span>
      {showSourceLink && (
        <a
          href={detail.source_url}
          target="_blank"
          rel="noopener noreferrer"
          className={`-my-1.5 inline-flex min-h-11 shrink-0 items-center gap-0.5 rounded-[8px] px-1.5 font-semibold text-fg-neutral-muted underline underline-offset-4 hover:bg-layer-fill hover:text-fg-neutral ${PRESS_MOTION}`}
        >
          <span>원문</span>
          <ArrowSquareOut size={13} aria-hidden className="shrink-0" />
        </a>
      )}
    </div>
  );

  if (inDrawer) {
    return (
      <header className="flex items-start gap-3.5">
        {drawerPosterImage ? (
          <button
            type="button"
            onClick={() =>
              onZoom(drawerPosterImage.view_url, drawerPosterImage.alt || detail.title)
            }
            aria-label="포스터 크게 보기"
            className={`shrink-0 overflow-hidden rounded-[6px] ${PRESS_MOTION}`}
          >
            <NoticeThumb notice={detail} className="h-[84px] w-[67px]" />
          </button>
        ) : (
          <NoticeThumb notice={detail} className="h-[84px] w-[67px]" />
        )}
        <div className="min-w-0 flex-1 pt-0.5">
          <Title
            ref={titleRef}
            className="text-balance text-[20px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral"
          >
            {cardTitle(detail)}
          </Title>
          {sourceLine}
        </div>
      </header>
    );
  }

  return (
    <header>
      <Title
        ref={titleRef}
        className="text-balance text-[24px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral"
      >
        {cardTitle(detail)}
      </Title>
      {sourceLine}
    </header>
  );
}
