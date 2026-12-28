"use client";

import { ArrowUpRight, CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { type MouseEvent, type ReactNode, useState } from "react";
import { KlasSheet } from "@/features/guide/KlasSheet";
import type { StepDoorAction } from "./termText";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";

export const WIDE = "h-auto min-h-12 w-full py-2.5 text-center leading-[1.3] break-keep pressable";

const ROW_LINK =
  "pressable flex min-h-12 w-full cursor-pointer items-center justify-between gap-3 py-3 text-left text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral transition-colors hover:text-fg-neutral";

function openNoticeWithPanel(
  e: MouseEvent<HTMLAnchorElement>,
  id: string,
  onOpen: (id: string) => void,
) {
  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  if (!window.matchMedia("(min-width: 1280px)").matches) return;
  e.preventDefault();
  onOpen(id);
}

/** KLAS 경로를 `이름 값` 두 칸으로 보여 주는 줄. */
export function KlasPathRow({ path }: { path: string }) {
  return (
    <dl className="flex min-h-12 items-baseline justify-between gap-4 border-y border-stroke-neutral-muted py-3">
      <dt className="shrink-0 text-[14px] font-normal leading-[1.45] text-fg-neutral-muted">
        KLAS 경로
      </dt>
      <dd className="min-w-0 break-keep text-right text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
        {path}
      </dd>
    </dl>
  );
}

/** 상세에서 가장 큰 버건디 버튼 하나(`…에서 신청하기 ↗`, `공지에서 신청 방법 보기 ›`, `KLAS 메뉴 위치 보기 ›`). */
export function PrimaryStepDoor({
  action,
  onOpenNotice,
}: {
  action: StepDoorAction;
  onOpenNotice: (id: string) => void;
}) {
  const [klas, setKlas] = useState<string | null>(null);

  if (action.kind === "external") {
    return (
      <a
        href={action.url}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={`${action.label} (새 창)`}
        className={`${BUTTON_PRIMARY} ${WIDE}`}
      >
        <span>{action.label}</span>
        <ArrowUpRight size={18} weight="bold" aria-hidden className="shrink-0" />
      </a>
    );
  }

  if (action.kind === "klas") {
    return (
      <>
        <button
          type="button"
          aria-haspopup="dialog"
          onClick={() => setKlas(action.klasId)}
          className={`${BUTTON_PRIMARY} ${WIDE}`}
        >
          <span>{action.label}</span>
          <CaretRight size={18} weight="bold" aria-hidden className="shrink-0" />
        </button>
        <KlasSheet klasId={klas} onClose={() => setKlas(null)} />
      </>
    );
  }

  return (
    <Link
      href={`/notice/?id=${encodeURIComponent(action.noticeId)}`}
      onClick={(e) => openNoticeWithPanel(e, action.noticeId, onOpenNotice)}
      className={`${BUTTON_PRIMARY} ${WIDE}`}
    >
      <span>{action.label}</span>
      <CaretRight size={18} weight="bold" aria-hidden className="shrink-0" />
    </Link>
  );
}

/** 화면 폭을 다 쓰는 이어진 줄들(`공지 보기 ›`, `등록한 마감 수정 ›`, `등록금 가이드 ›`). */
export function TaskConnectedRows({
  noticeId,
  showNotice,
  canEdit,
  onEdit,
  guide,
  onOpenNotice,
  leadingRow,
}: {
  noticeId?: string | null;
  showNotice: boolean;
  canEdit: boolean;
  onEdit: () => void;
  guide: { label: string; href: string } | null;
  onOpenNotice: (id: string) => void;
  leadingRow?: ReactNode;
}) {
  const hasNoticeRow = Boolean(noticeId && showNotice);
  if (!leadingRow && !hasNoticeRow && !canEdit && !guide) return null;

  return (
    <div className="divide-y divide-stroke-neutral-muted border-y border-stroke-neutral-muted">
      {leadingRow}
      {hasNoticeRow && noticeId && (
        <Link
          href={`/notice/?id=${encodeURIComponent(noticeId)}`}
          onClick={(e) => openNoticeWithPanel(e, noticeId, onOpenNotice)}
          className={ROW_LINK}
        >
          <span>공지 보기</span>
          <CaretRight size={16} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
        </Link>
      )}
      {canEdit && (
        <button type="button" onClick={onEdit} className={ROW_LINK}>
          <span>등록한 마감 수정</span>
          <CaretRight size={16} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
        </button>
      )}
      {guide && (
        <Link href={guide.href} className={ROW_LINK}>
          <span>{guide.label}</span>
          <CaretRight size={16} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
        </Link>
      )}
    </div>
  );
}
