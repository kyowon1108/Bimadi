"use client";

import { BookmarkSimple } from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext } from "react";
import type { NoticeSummary } from "@/shared/api/types";
import { useBookmarkAction } from "./useBookmarkAction";
import { prefetchNoticeDetail } from "./useSaveNotice";

const SaveRemoveContext = createContext<((noticeId: string) => void) | null>(null);

/** `/saved/`처럼 찜 취소 시 카드가 사라지는 화면에서 되돌리기·초점 복구를 위임한다. */
export function SaveRemoveProvider({
  onRemove,
  children,
}: {
  onRemove: (noticeId: string) => void;
  children: ReactNode;
}) {
  return <SaveRemoveContext.Provider value={onRemove}>{children}</SaveRemoveContext.Provider>;
}

/** 누르는 넓이는 44px, 보이는 원은 36px(rounded-full)로 모든 화면의 아이콘 단추와 맞춘다. */
export function SaveButton({
  notice,
  plain = false,
  className = "",
}: {
  notice: NoticeSummary;
  plain?: boolean;
  className?: string;
}) {
  const qc = useQueryClient();
  const toggleBookmark = useBookmarkAction();
  const onRemove = useContext(SaveRemoveContext);
  const saved = notice.bookmarked;
  const opensPicker = !saved && !notice.is_closed && notice.open_deadline_count > 0;

  const prefetch = () => {
    if (!opensPicker) return;
    prefetchNoticeDetail(qc, notice.id);
  };

  const refocus = () => {
    requestAnimationFrame(() => {
      if (document.activeElement !== document.body) return;
      document
        .querySelector<HTMLElement>(`[data-save="${CSS.escape(notice.id)}"]`)
        ?.focus({ preventScroll: true });
    });
  };

  return (
    <button
      type="button"
      data-save={notice.id}
      aria-pressed={saved}
      aria-haspopup={opensPicker ? "dialog" : undefined}
      aria-label={`${notice.title} 찜하기`}
      title={saved ? "찜함" : "찜하기"}
      onPointerDown={prefetch}
      onMouseEnter={prefetch}
      onFocus={prefetch}
      onClick={(e) => {
        e.stopPropagation();
        void toggleBookmark(notice, {
          onRemove: onRemove ?? undefined,
          onSettled: refocus,
        });
      }}
      className={`group/save inline-flex h-[44px] w-[44px] items-center justify-center [-webkit-tap-highlight-color:transparent] ${className}`}
    >
      <span
        className={`inline-flex h-[36px] w-[36px] items-center justify-center rounded-full transition-[background-color,color,transform] duration-150 ease-out group-hover/save:bg-layer-fill group-active/save:scale-95 motion-reduce:transition-none motion-reduce:group-active/save:scale-100 ${
          plain
            ? saved
              ? "text-fg-brand"
              : "text-fg-neutral-muted"
            : `bg-layer-default outline outline-1 -outline-offset-1 outline-[var(--image-outline)] ${
                saved ? "text-fg-brand" : "text-fg-neutral"
              }`
        }`}
      >
        <BookmarkSimple size={18} weight={saved ? "fill" : "regular"} aria-hidden />
      </span>
    </button>
  );
}
