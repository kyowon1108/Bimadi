"use client";

import { CaretLeft } from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { DetailSkeleton } from "@/features/notices/detail/DetailSkeleton";
import {
  DetailTopActions,
  type NoticeDetailHeaderState,
  NoticeDetailPanel,
} from "@/features/notices/NoticeDetailPanel";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { useSmartBack } from "@/shared/lib/navOrigin";
import { usePageTitle } from "@/shared/lib/usePageTitle";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";

/** /notice/?id=…, /notices/…, /n/… 세 주소가 모두 이 화면을 연다. */
function useNoticeId(): string {
  const fromQuery = useSearchParams().get("id");
  const pathname = usePathname() || "";
  if (fromQuery) return fromQuery;
  const match = pathname.match(/^\/(?:notices|n)\/([^/]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

function NoticeDetailBody({
  onHeaderChange,
}: {
  onHeaderChange: (state: NoticeDetailHeaderState | null) => void;
}) {
  const id = useNoticeId();

  if (!id) {
    return (
      <div className="panel">
        <StateMessage
          kind="empty"
          title="공지를 찾을 수 없어요"
          action={
            <Link href="/list/" className={STATE_BUTTON}>
              전체 공지
            </Link>
          }
        />
      </div>
    );
  }

  return <NoticeDetailPanel key={id} noticeId={id} onHeaderChange={onHeaderChange} />;
}

export default function NoticePage() {
  const goBack = useSmartBack("/");
  const [header, setHeader] = useState<NoticeDetailHeaderState | null>(null);

  usePageTitle(header?.title);

  const actions = header ? <DetailTopActions onShare={header.onShare} /> : undefined;

  return (
    <AppShell
      variant="standard"
      hideMobileNav
      onBack={goBack}
      title={header?.titleHiddenAbove ? header.title : ""}
      actions={actions}
    >
      <div className={`${PAGE} ${PAGE_X} md:py-6`}>
        <div className="hidden md:mb-6 md:flex md:h-11 md:items-center md:justify-between">
          <button
            type="button"
            onClick={goBack}
            className="-ml-2.5 inline-flex h-11 min-w-11 items-center gap-1 rounded-[8px] pl-2 pr-3 text-[13px] font-semibold text-fg-neutral-muted transition-[background-color,color,transform] duration-150 ease-out hover:bg-layer-fill hover:text-fg-neutral active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100"
          >
            <CaretLeft size={22} aria-hidden />
            뒤로
          </button>
          {actions ? <div className="-mr-2.5 flex items-center gap-1">{actions}</div> : null}
        </div>
        <Suspense fallback={<DetailSkeleton noticeId="" standalone />}>
          <NoticeDetailBody onHeaderChange={setHeader} />
        </Suspense>
      </div>
    </AppShell>
  );
}
