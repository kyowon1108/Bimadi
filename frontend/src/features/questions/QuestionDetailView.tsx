"use client";

import { CaretLeft, ShareNetwork } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useRef, useState } from "react";
import { useStickyBarTitle } from "@/features/guide/useStickyBarTitle";
import { NoticeDetailPanel } from "@/features/notices/NoticeDetailPanel";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { api } from "@/shared/api/client";
import { useSmartBack } from "@/shared/lib/navOrigin";
import { useNoticePanel } from "@/shared/lib/useNoticePanel";
import { usePageTitle } from "@/shared/lib/usePageTitle";
import { AppShell, TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { SidePanel } from "@/shared/ui/SidePanel";
import { useToast } from "@/shared/ui/Toast";
import { AnswerArticle, QuestionDetailSkeleton } from "./detail/AnswerArticle";

function QuestionDetailInner({
  onBarTitleChange,
}: {
  onBarTitleChange: (title: string) => void;
}) {
  const id = (useSearchParams().get("id") ?? "").trim();
  const titleRef = useRef<HTMLHeadingElement>(null);

  const detailQuery = useQuery({
    queryKey: ["questions", "detail", id],
    queryFn: () => api.getQuestionDetail(id),
    enabled: Boolean(id),
    retry: (count, err) => {
      if (err instanceof Error && err.message === "없는 질문이에요") return false;
      return count < 1;
    },
  });

  const detail = detailQuery.data ?? null;
  usePageTitle(detail?.question, "가이드");
  const panel = useNoticePanel({
    items: detail?.notices,
    basePath: "/ask/view/",
  });

  useStickyBarTitle(titleRef, detail?.id, detail?.question, onBarTitleChange);

  const notFound =
    !id ||
    (detailQuery.isError &&
      detailQuery.error instanceof Error &&
      detailQuery.error.message === "없는 질문이에요");

  return (
    <>
      {!detail && <h1 className="sr-only">가이드</h1>}
      {notFound ? (
        <StateMessage
          kind="empty"
          title="질문을 찾을 수 없어요"
          action={
            <Link href="/ask/" className={`${STATE_BUTTON} pressable`}>
              가이드
            </Link>
          }
        />
      ) : detailQuery.isPending ? (
        <QuestionDetailSkeleton />
      ) : !detail ? (
        <StateMessage
          kind="error"
          title="답을 불러오지 못했어요"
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
      ) : (
        <AnswerArticle
          detail={detail}
          titleRef={titleRef}
          onOpenNotice={panel.open}
        />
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

export function QuestionDetailView() {
  const goBack = useSmartBack("/ask/");
  const toast = useToast();
  const [barTitle, setBarTitle] = useState("");

  const share = useCallback(async () => {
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
      hideMobileNav
      onBack={goBack}
      title={barTitle}
      actions={
        <button
          type="button"
          onClick={share}
          aria-label="공유"
          title="공유"
          className={TOP_BAR_ICON_BUTTON}
        >
          <ShareNetwork size={22} aria-hidden />
        </button>
      }
    >
      <div className={`${PAGE} ${PAGE_X} pb-8 pt-1 md:py-6`}>
        <div className="hidden md:mb-6 md:flex md:h-11 md:items-center">
          <button
            type="button"
            onClick={goBack}
            className="pressable -ml-2.5 inline-flex h-11 min-w-11 items-center gap-1 rounded-[8px] pl-2 pr-3 text-[15px] font-semibold text-fg-neutral-muted hover:bg-layer-fill-pressed hover:text-fg-neutral"
          >
            <CaretLeft size={22} aria-hidden />
            뒤로
          </button>
        </div>

        <div className="w-full">
          <Suspense
            fallback={
              <>
                <h1 className="sr-only">가이드</h1>
                <QuestionDetailSkeleton />
              </>
            }
          >
            <QuestionDetailInner onBarTitleChange={setBarTitle} />
          </Suspense>
        </div>
      </div>
    </AppShell>
  );
}
