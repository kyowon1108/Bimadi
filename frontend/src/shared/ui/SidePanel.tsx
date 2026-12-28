"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * 1280px부터 뒤 화면 위에 fixed로 뜨는 공지 상세 창.
 * 뒤 화면 폭·칸 수·스크롤은 움직이지 않고, 오른쪽 밖에서 들어왔다가 같은 길로 나간다.
 */
export function SidePanel({
  open = true,
  closing = false,
  label = "공지 상세",
  onClose,
  children,
}: {
  open?: boolean;
  closing?: boolean;
  label?: string;
  onClose?: () => void;
  children: ReactNode;
}) {
  const [mounted, setMounted] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const pressedBackdropRef = useRef(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!mounted || !open || closing) return;
    dialogRef.current?.focus({ preventScroll: true });
  }, [mounted, open, closing]);

  // Esc는 창 안에 열린 포스터 확대·시트·팝오버가 먼저 닫히고, 없을 때만 이 창을 닫는다.
  useEffect(() => {
    if (!open || closing || !onClose) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (document.querySelector("dialog[open]")) return;
      e.preventDefault();
      onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, closing, onClose]);

  if (!mounted || !open) return null;

  return createPortal(
    <div
      data-side-panel-managed={onClose ? "true" : undefined}
      data-closing={closing ? "true" : undefined}
      className="side-panel-layer fixed inset-0 z-[45] hidden xl:block"
    >
      {/* 뒤 화면 전체(왼쪽 메뉴 포함)를 덮어 클릭을 막는 어두운 막 */}
      <div
        aria-hidden
        onPointerDown={(e) => {
          pressedBackdropRef.current = e.target === e.currentTarget;
        }}
        onClick={(e) => {
          if (pressedBackdropRef.current && e.target === e.currentTarget) {
            pressedBackdropRef.current = false;
            onClose?.();
          } else {
            pressedBackdropRef.current = false;
          }
        }}
        className="side-panel-backdrop fixed inset-0"
      />

      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        data-side-panel-scroll
        onPointerDown={() => {
          pressedBackdropRef.current = false;
        }}
        className="side-panel-sheet fixed bottom-3 right-3 top-3 flex w-[480px] max-w-[calc(100vw-24px)] flex-col overflow-y-auto overscroll-contain rounded-[12px] border border-[var(--edge-card-hover)] bg-layer-default shadow-[var(--shadow-floating)] outline-none"
      >
        {children}
      </div>
    </div>,
    document.body,
  );
}
