"use client";

import { CaretLeft } from "@phosphor-icons/react";
import type { KeyboardEvent } from "react";

/** 시트·공지 상세 창 같은 모달이 위에 떠 있지 않을 때만 Escape로 상세를 닫는다. */
export function handleDetailEscape(onClose: () => void) {
  return (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== "Escape" || e.defaultPrevented) return;
    if (e.target instanceof Node && !e.currentTarget.contains(e.target)) return;
    if (document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]')) return;
    e.preventDefault();
    onClose();
  };
}

/** 오른쪽 칸(또는 태블릿 상세)을 일정 목록으로 되돌린다. 폰에서는 상단바(`‹ 일정`)가 맡는다. */
export function BackToTodo({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="hidden min-h-11 items-center gap-1 self-start rounded-[8px] pr-2 text-[15px] font-semibold text-fg-neutral-muted hover:text-fg-neutral md:inline-flex"
    >
      <CaretLeft size={18} weight="bold" aria-hidden />목록
    </button>
  );
}
