"use client";

import { X } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ReportLink } from "@/features/reports/ReportLink";
import { api, isMissingError } from "@/shared/api/client";
import type { DeadlineItem, NoticeSummary } from "@/shared/api/types";
import { TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { useToast } from "@/shared/ui/Toast";
import { NoticeAttachmentsSection } from "./detail/DetailAttachments";
import { DetailActionRow, StickyBookingBox } from "./detail/DetailBookingBox";
import { PosterZoomDialog, ProductCoverStage, type ZoomTarget } from "./detail/DetailCoverStage";
import { type DetailScheduleAction, InlineDecisionBlock } from "./detail/DetailDeadlines";
import { DetailGuideLink } from "./detail/DetailGuideLink";
import {
  DetailTitleHeader,
  DetailTopActions,
  DrawerTopBar,
  type NoticeDetailHeaderState,
} from "./detail/DetailHeader";
import {
  MergedSourcesSection,
  PastNoticesSection,
  RelatedShelvesSection,
} from "./detail/DetailRelatedSections";
import { RemainingImagesSection } from "./detail/DetailRemainingImages";
import { DetailSkeleton } from "./detail/DetailSkeleton";
import {
  findCachedNoticeSummary,
  sortActionableDeadlines,
  stripLeadingTitleFromBody,
} from "./detail/detailHelpers";
import type { HeroState } from "./detail/imageLoader";
import { hasNoticeBody, NoticeBody } from "./NoticeBody";
import { factsCardSurface, NoticeFactsCard } from "./NoticeFacts";
import { statusIn } from "./noticeFacts";
import { NoticeTimeline } from "./NoticeTimeline";
import { findRecord, hasRegistered, registeredOf } from "./savedRecord";
import { SchedulePicker } from "./SchedulePicker";
import { STATE_BUTTON, StateMessage } from "./StateMessage";
import { useBookmarkAction } from "./useBookmarkAction";
import { getCurrentBookmarkRecord, getCurrentBookmarked } from "./useSaveNotice";

export { DetailTopActions, type NoticeDetailHeaderState };

/** 공지 상세 화면. 단독(/notice/)은 1024px부터 오른쪽 고정 마감·금액·단추 상자, 목록 옆 창은 뜬 창 한 장. */
export function NoticeDetailPanel({
  noticeId,
  preview,
  closing = false,
  onClose,
  onSelectNotice,
  onTitleChange,
  onHeaderChange,
}: {
  noticeId: string;
  preview?: NoticeSummary | null;
  closing?: boolean;
  onClose?: () => void;
  onSelectNotice?: (id: string) => void;
  onTitleChange?: (title: string) => void;
  onHeaderChange?: (state: NoticeDetailHeaderState | null) => void;
}) {
  const standalone = !onClose;
  const inDrawer = Boolean(onClose);

  const [activeId, setActiveId] = useState(noticeId);
  const [swapCount, setSwapCount] = useState(0);
  const [titleHiddenAbove, setTitleHiddenAbove] = useState(false);
  const [heroState, setHeroState] = useState<HeroState>({ mode: "checking", posterUrl: "" });
  const [zoom, setZoom] = useState<ZoomTarget | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);

  const prevNoticeIdRef = useRef(noticeId);
  const articleRef = useRef<HTMLElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const queryClient = useQueryClient();
  const toggleBookmark = useBookmarkAction();
  const toast = useToast();

  useEffect(() => {
    const changed = prevNoticeIdRef.current !== noticeId;
    if (changed) {
      prevNoticeIdRef.current = noticeId;
      setSwapCount((c) => c + 1);
      // 처음 열 때는 되돌리지 않는다. 표지가 먼저 알린 값을 덮으면 공고문 그림이 끝내 안 나온다
      setHeroState({ mode: "checking", posterUrl: "" });
      setPickerOpen(false);
    }
    setActiveId(noticeId);
    setZoom(null);
    setTitleHiddenAbove(false);
    if (standalone) {
      window.scrollTo({ top: 0 });
    } else {
      const scroller =
        articleRef.current?.closest<HTMLElement>("[data-side-panel-scroll], aside") ??
        document.querySelector<HTMLElement>("[data-side-panel-scroll]");
      scroller?.scrollTo({ top: 0 });
      // 창 안에서 다른 공지로 바뀔 때 언마운트된 링크 때문에 초점이 BODY로 빠지지 않게 한다.
      if (changed) scroller?.focus({ preventScroll: true });
    }
  }, [noticeId, standalone]);

  // SidePanel이 직접 Esc를 관리하지 않는 호출부(QuestionDetailView 등)만 보조로 닫는다.
  useEffect(() => {
    if (!onClose) return;
    const onKeyDown = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (articleRef.current?.closest('[data-side-panel-managed="true"]')) return;
      if (zoom || document.querySelector("dialog[open]")) return;
      e.preventDefault();
      onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose, zoom]);

  const { data: detail, isPending, isError, error, refetch } = useQuery({
    queryKey: ["notice", activeId],
    queryFn: () => api.getNoticeDetail(activeId),
  });
  const resolvedPreview = useMemo(() => {
    if (preview && preview.id === activeId) return preview;
    return findCachedNoticeSummary(queryClient, activeId);
  }, [activeId, preview, queryClient]);

  const bookmarked = getCurrentBookmarked(
    queryClient,
    activeId,
    Boolean(detail?.bookmarked),
  );

  const { data: bookmarks } = useQuery({
    queryKey: ["bookmarks"],
    queryFn: api.getBookmarks,
    enabled: bookmarked,
  });
  const related = useQuery({
    queryKey: ["notice-related", activeId],
    queryFn: () => api.getRelated(activeId),
  });

  const share = useCallback(async () => {
    const url = `${window.location.origin}/notices/${encodeURIComponent(activeId)}`;
    try {
      await navigator.clipboard.writeText(url);
      toast("링크를 복사했어요.");
    } catch {
      toast("링크를 복사하지 못했어요.", { failed: true });
    }
  }, [activeId, toast]);

  const handleSelectRelated = useCallback(
    (nextId: string) => {
      if (onSelectNotice) {
        onSelectNotice(nextId);
        return;
      }
      setSwapCount((c) => c + 1);
      setActiveId(nextId);
      setPickerOpen(false);
      setHeroState({ mode: "checking", posterUrl: "" });
      const scroller =
        articleRef.current?.closest<HTMLElement>("[data-side-panel-scroll], aside") ??
        document.querySelector<HTMLElement>("[data-side-panel-scroll]");
      scroller?.scrollTo({ top: 0 });
      scroller?.focus({ preventScroll: true });
    },
    [onSelectNotice],
  );

  const detailId = detail?.id;
  const detailTitle = detail?.title;

  useEffect(() => {
    if (detailTitle && onTitleChange) onTitleChange(detailTitle);
  }, [detailTitle, onTitleChange]);

  useEffect(() => {
    const el = titleRef.current;
    if (!el || !detailId) {
      setTitleHiddenAbove(false);
      return;
    }
    const scrollRoot = standalone ? null : el.closest<HTMLElement>("[data-side-panel-scroll], aside");
    const observer = new IntersectionObserver(
      ([entry]) => {
        const topLimit = (entry.rootBounds?.top ?? 0) + 60;
        setTitleHiddenAbove(!entry.isIntersecting && entry.boundingClientRect.top < topLimit);
      },
      { root: scrollRoot, rootMargin: "-56px 0px 0px 0px", threshold: 0 },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [detailId, standalone]);

  useEffect(() => {
    if (!onHeaderChange) return;
    if (!detailId || detailTitle === undefined) {
      onHeaderChange(null);
      return;
    }
    onHeaderChange({ title: detailTitle, titleHiddenAbove, onShare: share });
  }, [detailId, detailTitle, onHeaderChange, share, titleHiddenAbove]);

  useEffect(() => () => onHeaderChange?.(null), [onHeaderChange]);

  const actionableDeadlines = useMemo(
    () =>
      detail && detail.analysis_source !== "pending"
        ? sortActionableDeadlines(detail.deadlines)
        : [],
    [detail],
  );

  const openActionableDeadlines = useMemo(
    () => actionableDeadlines.filter((d) => !statusIn(detail, d.ends_at).isClosed),
    [actionableDeadlines, detail],
  );

  const querySavedRecord = useMemo(
    () => (bookmarked ? findRecord(bookmarks?.items, activeId) : null),
    [activeId, bookmarked, bookmarks?.items],
  );
  const savedRecord = getCurrentBookmarkRecord(queryClient, activeId, querySavedRecord);
  const registeredDeadlines = useMemo(
    () => (bookmarked ? registeredOf(savedRecord) : []),
    [bookmarked, savedRecord],
  );
  const isRegistered = bookmarked && hasRegistered(savedRecord);

  const selectedDeadline = useMemo<DeadlineItem | null>(() => {
    if (!detail || detail.analysis_source === "pending") return null;
    if (savedRecord?.selected_ends_at) {
      const fromSaved = actionableDeadlines.find(
        (d) =>
          d.ends_at === savedRecord.selected_ends_at &&
          d.label === savedRecord.selected_deadline_label,
      );
      if (fromSaved) return fromSaved;
    }
    if (detail.primary_deadline?.is_actionable) {
      const fromPrimary = actionableDeadlines.find(
        (d) =>
          d.ends_at === detail.primary_deadline?.ends_at &&
          d.label === detail.primary_deadline?.label,
      );
      return fromPrimary ?? detail.primary_deadline;
    }
    return openActionableDeadlines[0] ?? actionableDeadlines[0] ?? null;
  }, [actionableDeadlines, detail, openActionableDeadlines, savedRecord]);

  const hasOpenDeadlines = useMemo(() => {
    if (!detail || detail.analysis_source === "pending" || detail.is_closed) return false;
    if (openActionableDeadlines.length > 0) return true;
    return Boolean(
      selectedDeadline &&
        selectedDeadline.is_actionable &&
        !statusIn(detail, selectedDeadline.ends_at).isClosed,
    );
  }, [detail, openActionableDeadlines.length, selectedDeadline]);

  // 등록했는지 모를 때(찜 목록이 늦거나 실패)는 단추를 두지 않는다. `등록`으로 열면 앞서 등록한 것이 지워진다
  const scheduleAction: DetailScheduleAction =
    bookmarked && savedRecord && hasOpenDeadlines ? (isRegistered ? "수정" : "등록") : null;

  const cleanedBody = useMemo(
    () =>
      detail
        ? stripLeadingTitleFromBody(detail, detail.body, detail.body_text)
        : { body: null, bodyText: "" },
    [detail],
  );

  if (isPending) {
    return (
      <DetailSkeleton
        noticeId={activeId}
        standalone={standalone}
        preview={resolvedPreview}
        closing={closing}
        onClose={onClose}
      />
    );
  }

  // 이미 보여 준 공지가 있으면 뒤에서 다시 읽다 실패해도 그대로 둔다. 내려간 공지만 알린다.
  const missing = isError && isMissingError(error);
  if (!detail || missing) {
    return (
      <div
        data-panel-closing={closing ? "true" : undefined}
        className={standalone ? "panel" : "bg-layer-default"}
      >
        {onClose && (
          <div className="flex h-14 items-center justify-end px-4">
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className={`-mr-2.5 ${TOP_BAR_ICON_BUTTON}`}
            >
              <X size={24} aria-hidden />
            </button>
          </div>
        )}
        {missing ? (
          <StateMessage
            kind="empty"
            title="공지를 찾을 수 없어요"
            action={
              <Link href="/list/" className={STATE_BUTTON}>
                전체 공지
              </Link>
            }
          />
        ) : (
          <StateMessage
            kind="error"
            title="공지를 불러오지 못했어요"
            action={
              <button type="button" className={STATE_BUTTON} onClick={() => refetch()}>
                다시 시도
              </button>
            }
          />
        )}
      </div>
    );
  }

  const fullPageHref = `/notice/?id=${encodeURIComponent(activeId)}`;
  const pending = detail.analysis_source === "pending";
  const allDeadlines = pending ? [] : detail.deadlines;
  const effectiveHeroState: HeroState = inDrawer ? { mode: "cover", posterUrl: "" } : heroState;

  const canBookmark =
    bookmarked ||
    hasOpenDeadlines ||
    !selectedDeadline ||
    !statusIn(detail, selectedDeadline.ends_at).isClosed;

  const handleToggleBookmark = () => {
    void toggleBookmark(
      { ...detail, bookmarked },
      {
        knownRecord: savedRecord ?? undefined,
        hasOpenDeadlines,
      },
    );
  };

  const similarNotices = related.data?.similar ?? [];
  const sameSourceNotices = related.data?.same_source ?? [];
  const pastNotices = related.data?.past ?? [];

  return (
    <article
      ref={articleRef}
      data-panel-closing={closing ? "true" : undefined}
      className={`[overflow-wrap:anywhere] [word-break:keep-all] ${
        standalone ? "flex flex-col gap-6" : "flex min-h-full flex-col bg-layer-default"
      }`}
    >
      <div
        className={
          standalone
            ? "lg:grid lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start lg:gap-8 xl:grid-cols-[minmax(0,1fr)_360px]"
            : "flex min-h-full flex-col"
        }
      >
        <div className={standalone ? "flex min-w-0 flex-col gap-4" : "flex min-h-full flex-col"}>
          {onClose && (
            <DrawerTopBar
              detail={detail}
              fullPageHref={fullPageHref}
              titleHiddenAbove={titleHiddenAbove}
              onShare={share}
              onClose={onClose}
            />
          )}

          {standalone && (
            <ProductCoverStage
              detail={detail}
              standalone
              onHeroStateChange={setHeroState}
              onZoom={(url, alt, quick) => setZoom({ url, alt, quick })}
            />
          )}

          <div
            key={inDrawer ? activeId : undefined}
            className={
              standalone
                ? "flex flex-col gap-3 md:gap-4"
                : `flex flex-1 flex-col gap-3 px-4 pb-4 pt-1 ${swapCount > 0 ? "side-panel-content" : ""}`
            }
          >
            <DetailTitleHeader
              detail={detail}
              inDrawer={inDrawer}
              titleRef={titleRef}
              onZoom={(url, alt) => setZoom({ url, alt })}
            />

            <InlineDecisionBlock
              key={`decision-${detail.id}`}
              detail={detail}
              actionableDeadlines={actionableDeadlines}
              selectedDeadline={selectedDeadline}
              registeredDeadlines={registeredDeadlines}
              scheduleAction={scheduleAction}
              onOpenPicker={() => setPickerOpen(true)}
              className={standalone ? "lg:hidden" : ""}
            />

            <NoticeFactsCard detail={detail} inDrawer={inDrawer} />

            {detail.guide && <DetailGuideLink guide={detail.guide} />}

            <NoticeTimeline key={`timeline-${detail.id}`} deadlines={allDeadlines} inDrawer={inDrawer} />

            <RemainingImagesSection
              detail={detail}
              heroState={effectiveHeroState}
              inDrawer={inDrawer}
              onZoom={(url, alt) => setZoom({ url, alt })}
            />

            {hasNoticeBody(cleanedBody.body, cleanedBody.bodyText) && (
              <section aria-label="본문" className={factsCardSurface(inDrawer)}>
                <h3 className="mb-3 text-[14px] font-bold leading-[20px] text-fg-neutral">본문</h3>
                <NoticeBody
                  key={detail.id}
                  body={cleanedBody.body}
                  bodyText={cleanedBody.bodyText}
                  collapsible
                  alwaysExpand={pending}
                  expandOnXl={standalone}
                  inDrawer={inDrawer}
                />
              </section>
            )}

            {detail.attachments.length > 0 && (
              <NoticeAttachmentsSection
                key={detail.id}
                attachments={detail.attachments}
                inDrawer={inDrawer}
              />
            )}

            <MergedSourcesSection
              mergedSources={detail.merged_sources}
              sourceUrl={detail.source_url}
              inDrawer={inDrawer}
            />

            <PastNoticesSection items={pastNotices} inDrawer={inDrawer} />

            <ReportLink key={`report-${detail.id}`} noticeId={detail.id} />

            {inDrawer && (
              <RelatedShelvesSection
                detail={detail}
                similar={similarNotices}
                sameSource={sameSourceNotices}
                standalone={false}
                onSelectRelated={handleSelectRelated}
              />
            )}
          </div>

          {!standalone && (
            <div className="sticky bottom-0 z-20 mt-auto border-t border-stroke-neutral-muted bg-layer-default px-4 py-3 pb-[calc(12px+var(--safe-bottom))]">
              <DetailActionRow
                detail={detail}
                saved={bookmarked}
                opensPicker={hasOpenDeadlines}
                canBookmark={canBookmark}
                onToggleBookmark={handleToggleBookmark}
              />
            </div>
          )}
        </div>

        {standalone && (
          <div className="hidden lg:block lg:self-stretch">
            <StickyBookingBox
              key={`booking-${detail.id}`}
              detail={detail}
              actionableDeadlines={actionableDeadlines}
              selectedDeadline={selectedDeadline}
              registeredDeadlines={registeredDeadlines}
              scheduleAction={scheduleAction}
              saved={bookmarked}
              opensPicker={hasOpenDeadlines}
              canBookmark={canBookmark}
              onOpenPicker={() => setPickerOpen(true)}
              onToggleBookmark={handleToggleBookmark}
            />
          </div>
        )}
      </div>

      {standalone && (
        <RelatedShelvesSection
          detail={detail}
          similar={similarNotices}
          sameSource={sameSourceNotices}
          standalone
        />
      )}

      {standalone && (
        <div className="keep-bottom fixed inset-x-0 bottom-0 z-30 border-t border-[var(--edge-card)] bg-layer-basement supports-[color:color-mix(in_srgb,red,red)]:bg-[color-mix(in_srgb,var(--color-bg-layer-basement)_94%,transparent)] px-4 pb-[calc(12px+var(--safe-bottom))] pt-3 backdrop-blur-md md:sticky md:inset-x-auto md:bottom-4 md:mx-0 md:rounded-[12px] md:border md:bg-layer-default md:p-2 md:shadow-[var(--shadow-floating)] lg:hidden">
          <DetailActionRow
            detail={detail}
            saved={bookmarked}
            opensPicker={hasOpenDeadlines}
            canBookmark={canBookmark}
            onToggleBookmark={handleToggleBookmark}
          />
        </div>
      )}

      <SchedulePicker
        noticeId={savedRecord?.notice_id ?? detail.id}
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
      />

      <PosterZoomDialog zoom={zoom} onClose={() => setZoom(null)} />
    </article>
  );
}
