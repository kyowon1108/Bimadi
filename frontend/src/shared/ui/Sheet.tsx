"use client";

import { ArrowLeft, X } from "@phosphor-icons/react";
import { type ReactNode, type Ref, useEffect, useId, useLayoutEffect, useRef } from "react";
import { watchSecondTap } from "@/shared/lib/doubleTap";
import { BUTTON_ICON } from "./buttons";

/** 폰에서는 아래에서 올라오는 창, 768px부터는 가운데 창. 치수는 SEED Bottom Sheet. */
export function Sheet({
  open,
  onClose,
  title,
  onBack,
  backRef,
  footer,
  tall = false,
  step = "",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  /** 창 안에서 한 단계 들어왔을 때 제목 왼쪽의 뒤로 */
  onBack?: () => void;
  backRef?: Ref<HTMLButtonElement>;
  footer?: ReactNode;
  /** 찾거나 넘겨 보는 긴 목록. 결과가 줄어도 창 높이가 바뀌지 않고, 스크롤은 안쪽이 맡는다. */
  tall?: boolean;
  /** 창을 닫지 않고 내용을 갈아 끼울 때 그 내용의 이름. 바뀌면 처음 뜬 것처럼 두 번 누름을 막는다. */
  step?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const pressedBackdrop = useRef(false);
  const isSecondTap = useRef<ReturnType<typeof watchSecondTap> | null>(null);
  const titleId = useId();

  useLayoutEffect(() => {
    if (open) isSecondTap.current = watchSecondTap();
  }, [open, step]);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) {
      openerRef.current =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
      el.showModal();
      // 입력 칸에 두면 폰에서 키보드가 먼저 올라와 창을 가린다. 칸은 눌렀을 때만 쓴다
      el.focus({ preventScroll: true });
    }
    if (!open && el.open) el.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      tabIndex={-1}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.stopPropagation();
      }}
      onClose={(e) => {
        // React는 close를 부모로도 올린다. 마이 창 위에 뜬 시트를 닫을 때 마이 창까지 닫히지 않게 한다.
        e.stopPropagation();
        const opener = openerRef.current;
        openerRef.current = null;
        if (opener?.isConnected && (document.activeElement === document.body || !document.activeElement)) {
          opener.focus({ preventScroll: true });
        }
        onClose();
      }}
      onClickCapture={(e) => {
        if (!isSecondTap.current?.(e)) return;
        e.preventDefault();
        e.stopPropagation();
      }}
      onPointerDown={(e) => {
        e.stopPropagation();
        pressedBackdrop.current = e.target === ref.current;
      }}
      onClick={(e) => {
        e.stopPropagation();
        if (pressedBackdrop.current && e.target === ref.current) onClose();
      }}
      className="sheet m-0 mt-auto max-h-[88dvh] w-full max-w-none overflow-hidden rounded-t-[12px] border border-[var(--edge-card)] bg-layer-floating text-fg-neutral shadow-[var(--shadow-floating)] outline-none md:m-auto md:w-[440px] md:max-w-[calc(100%-32px)] md:rounded-[12px]"
    >
      {open && (
        <div className={`flex max-h-[88dvh] flex-col ${tall ? "h-[88dvh] md:h-[min(600px,85dvh)]" : ""}`}>
          <div className="flex shrink-0 items-start justify-between gap-2 pb-3 pt-5 ps-4 pe-2 md:ps-6 md:pe-3">
            <div className="flex min-h-11 min-w-0 flex-1 items-center gap-1">
              {onBack && (
                <button
                  ref={backRef}
                  type="button"
                  onClick={onBack}
                  aria-label="뒤로"
                  className={`${BUTTON_ICON} -ms-2 transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100`}
                >
                  <ArrowLeft size={20} weight="bold" aria-hidden className="rtl:-scale-x-100" />
                </button>
              )}
              <h2
                id={titleId}
                className="min-w-0 break-keep [overflow-wrap:anywhere] text-[20px] font-bold leading-[1.3] tracking-[-0.025em]"
              >
                {title}
              </h2>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className={`${BUTTON_ICON} transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100`}
            >
              <X size={20} weight="bold" aria-hidden />
            </button>
          </div>
          <div
            className={
              tall
                ? "flex min-h-0 flex-1 flex-col empty:hidden"
                : `relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 empty:hidden md:px-6 ${
                    footer ? "pb-2" : "pb-[calc(16px+var(--safe-bottom))] md:pb-6"
                  }`
            }
          >
            {children}
          </div>
          {footer && (
            <div className="shrink-0 px-4 pb-[calc(16px+var(--safe-bottom))] pt-3 md:px-6 md:pb-6">
              {footer}
            </div>
          )}
        </div>
      )}
    </dialog>
  );
}
