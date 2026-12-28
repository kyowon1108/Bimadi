"use client";

import { CaretLeft, ShareNetwork } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useStickyBarTitle } from "@/features/guide/useStickyBarTitle";
import { NoticeDetailPanel } from "@/features/notices/NoticeDetailPanel";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { UpcomingSheet } from "@/features/notices/UpcomingSheet";
import { useUpcomingWatches } from "@/features/notices/useUpcomingWatches";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import { isMissingError } from "@/shared/api/client";
import type { NoticeSummary, UpcomingNoticeItem } from "@/shared/api/types";
import { currentParams, replaceAddress } from "@/shared/lib/addressOnly";
import { useSmartBack } from "@/shared/lib/navOrigin";
import { useNoticePanel } from "@/shared/lib/useNoticePanel";
import { usePageTitle } from "@/shared/lib/usePageTitle";
import { AppShell, TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { SidePanel } from "@/shared/ui/SidePanel";
import { useToast } from "@/shared/ui/Toast";
import { SituationView } from "./SituationView";
import { themeApi } from "./themeApi";
import { ThemeDetailLayout } from "./ThemeDetailLayout";
import { ThemeDetailSkeleton } from "./ThemeDetailSkeleton";

/** /theme/?id=tuition 과 /themes/tuition 모두 이 화면을 연다. */
function useThemeId(): string {
  const fromQuery = useSearchParams().get("id")?.trim() ?? "";
  const pathname = usePathname() || "";
  if (fromQuery) return fromQuery;
  const match = pathname.match(/^\/themes?\/([^/]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

function ThemeDetailRoute({
  onBarTitleChange,
}: {
  onBarTitleChange: (title: string) => void;
}) {
  const id = useThemeId();
  return <ThemeDetailInner key={id} id={id} onBarTitleChange={onBarTitleChange} />;
}

function ThemeDetailInner({
  id,
  onBarTitleChange,
}: {
  id: string;
  onBarTitleChange: (title: string) => void;
}) {
  const searchParams = useSearchParams();
  const caseParam = searchParams.get("case")?.trim() ?? "";
  // 공지를 연 주소로 들어오면 그 공지가 있는 상황을 고른다. 창을 닫아도 그대로다.
  const [landedOn] = useState(() => searchParams.get("open")?.trim() ?? "");
  const titleRef = useRef<HTMLHeadingElement>(null);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});
  const [openedUpcoming, setOpenedUpcoming] = useState<UpcomingNoticeItem | null>(null);
  const watches = useUpcomingWatches();

  const detailQuery = useQuery({
    queryKey: ["theme", id],
    queryFn: () => themeApi.getThemeDetail(id),
    enabled: Boolean(id),
  });

  const detail = detailQuery.data ?? null;
  const notices = useMemo(
    () => (Array.isArray(detail?.notices) ? detail.notices : []),
    [detail?.notices],
  );
  const situations = useMemo(
    () => (Array.isArray(detail?.situations) ? detail.situations : []),
    [detail?.situations],
  );
  const defaultCaseId = detail?.default_case?.trim() ?? "";
  const activeSituation =
    situations.length > 0
      ? (situations.find((s) => Boolean(caseParam) && s.id === caseParam) ??
        situations.find((s) => Boolean(landedOn) && s.notice_ids.includes(landedOn)) ??
        situations.find((s) => Boolean(defaultCaseId) && s.id === defaultCaseId) ??
        situations[0])
      : null;
  usePageTitle(activeSituation?.tab || detail?.title, "가이드");

  const panelItems = useMemo(() => {
    const map = new Map<string, NoticeSummary>();
    for (const notice of notices) map.set(notice.id, notice);
    for (const situation of situations) {
      if (situation.notice && !map.has(situation.notice.id)) {
        map.set(situation.notice.id, situation.notice);
      }
    }
    return [...map.values()];
  }, [notices, situations]);

  const panel = useNoticePanel({
    items: panelItems,
    basePath: "/theme/",
  });

  const handleSelectSituation = useCallback(
    (nextCaseId: string) => {
      if (!detail) return;
      panel.detachHistory();
      const next = currentParams();
      next.set("id", detail.id);
      next.set("case", nextCaseId);
      next.delete("open");
      replaceAddress(`/theme/?${next.toString()}`);
    },
    [detail, panel],
  );

  // 다른 주제로 옮길 때 펼침, 시트, 스크롤을 초기화한다.
  useEffect(() => {
    setExpandedGroups({});
    setOpenedUpcoming(null);
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0 });
    }
  }, [id]);

  useStickyBarTitle(titleRef, detail?.id, detail?.title, onBarTitleChange);

  const toggleGroup = useCallback((key: string) => {
    setExpandedGroups((prev) => ({ ...prev, [key]: !prev[key] }));
  }, []);

  const missing = !id || (detailQuery.isError && isMissingError(detailQuery.error));

  if (missing) {
    return (
      <>
        <h1 className="sr-only">가이드</h1>
        <StateMessage
          kind="empty"
          title="주제를 찾을 수 없어요"
          action={
            <Link href="/ask/" className={`${STATE_BUTTON} pressable`}>
              가이드
            </Link>
          }
        />
      </>
    );
  }

  if (detailQuery.isPending) {
    return (
      <>
        <h1 className="sr-only">가이드</h1>
        <ThemeDetailSkeleton themeId={id} />
      </>
    );
  }

  if (detailQuery.isError && !detail) {
    return (
      <>
        <h1 className="sr-only">가이드</h1>
        <StateMessage
          kind="error"
          title="주제를 불러오지 못했어요"
          action={
            <button
              type="button"
              className={`${STATE_BUTTON} pressable`}
              onClick={() => detailQuery.refetch()}
            >
              다시 시도
            </button>
          }
        />
      </>
    );
  }

  if (!detail) return null;

  const coming = Array.isArray(detail.coming) ? detail.coming : [];

  return (
    <>
      <div className={activeSituation ? "flex flex-col gap-3" : "flex flex-col gap-9"}>
        <h1
          ref={titleRef}
          className="break-keep text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral text-balance [overflow-wrap:anywhere]"
        >
          {detail.title}
        </h1>

        {activeSituation ? (
          <SituationView
            themeTitle={detail.title}
            situations={situations}
            activeSituation={activeSituation}
            onSelectSituation={handleSelectSituation}
            notices={notices}
            coming={coming}
            activeNoticeId={panel.activeId}
            onOpenNotice={panel.open}
            isWatched={watches.isWatched}
            onSelectUpcoming={setOpenedUpcoming}
            onToggleWatch={watches.toggle}
          />
        ) : (
          <ThemeDetailLayout
            detail={detail}
            notices={notices}
            activeNoticeId={panel.activeId}
            onOpenNotice={panel.open}
            expandedGroups={expandedGroups}
            onToggleGroup={toggleGroup}
            isWatched={watches.isWatched}
            onSelectUpcoming={setOpenedUpcoming}
            onToggleWatch={watches.toggle}
          />
        )}
      </div>

      <SidePanel {...panel.panelProps}>
        {panel.noticeId && (
          <NoticeDetailPanel
            noticeId={panel.noticeId}
            preview={panel.preview}
            closing={panel.closing}
            onClose={panel.close}
            onSelectNotice={panel.open}
            onTitleChange={panel.setTitle}
          />
        )}
      </SidePanel>

      <UpcomingSheet
        item={openedUpcoming}
        watched={openedUpcoming ? watches.isWatched(openedUpcoming.id) : false}
        onToggleWatch={watches.toggle}
        onClose={() => setOpenedUpcoming(null)}
      />
      <HomeScreenGuide open={watches.guide} onClose={watches.closeGuide} />
    </>
  );
}

export function ThemeContent() {
  const [barTitle, setBarTitle] = useState("");
  const goBack = useSmartBack("/ask/");
  const toast = useToast();

  const handleShare = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      toast("링크를 복사했어요.");
    } catch {
      toast("링크를 복사하지 못했어요.", { failed: true });
    }
  }, [toast]);

  return (
    <AppShell
      variant="standard"
      onBack={goBack}
      title={barTitle}
      actions={
        <button
          type="button"
          onClick={() => void handleShare()}
          aria-label="공유"
          title="공유"
          className={TOP_BAR_ICON_BUTTON}
        >
          <ShareNetwork size={22} aria-hidden />
        </button>
      }
    >
      <div className={`${PAGE} ${PAGE_X} pb-8 pt-1 md:py-6`}>
        <div className="hidden md:mb-4 md:flex md:h-11 md:items-center">
          <button
            type="button"
            onClick={goBack}
            aria-label="가이드로 뒤로가기"
            className="pressable -ml-2.5 inline-flex h-11 min-w-11 items-center gap-1 rounded-[8px] pl-2 pr-3 text-[15px] font-semibold text-fg-neutral-muted hover:bg-layer-fill-pressed hover:text-fg-neutral"
          >
            <CaretLeft size={22} aria-hidden />
            뒤로
          </button>
        </div>

        <Suspense
          fallback={
            <>
              <h1 className="sr-only">가이드</h1>
              <ThemeDetailSkeleton />
            </>
          }
        >
          <ThemeDetailRoute onBarTitleChange={setBarTitle} />
        </Suspense>
      </div>
    </AppShell>
  );
}
