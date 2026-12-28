"use client";

import { createContext, type ReactNode, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

interface ToastOptions {
  /** 오른쪽 버튼. "되돌리기", "다시 시도" */
  action?: { label: string; onClick: () => void };
  /** 하려던 일이 되지 않았을 때. 화면 읽기 프로그램이 바로 읽는다. */
  failed?: boolean;
}

interface ToastItem extends ToastOptions {
  id: number;
  text: string;
}

type ShowToast = (text: string, options?: ToastOptions) => void;

const ToastContext = createContext<ShowToast>(() => {});

export const useToast = () => useContext(ToastContext);

/** 맨 위에 열려 있는 모달 창. 그 바깥은 보여도 눌리지 않는다. */
function topModal(): HTMLElement | null {
  return [...document.querySelectorAll<HTMLElement>("dialog:modal")].at(-1) ?? null;
}

/** 화면 아래에 잠깐 뜨는 알림. 한 번에 하나만 보이며, 모달 창이 열려 있으면 그 안에 그려 단추도 눌린다. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastItem | null>(null);
  const [layer, setLayer] = useState<HTMLElement | null>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const show = useCallback<ShowToast>((text, options) => {
    setLayer(topModal());
    setToast((prev) => ({ id: (prev?.id ?? 0) + 1, text, ...options }));
  }, []);

  useEffect(() => {
    if (!toast) return;
    const duration = toast.action ? 5000 : toast.failed ? 4000 : 2000;
    const timer = window.setTimeout(() => setToast(null), duration);
    return () => window.clearTimeout(timer);
  }, [toast]);

  // 알림이 떠 있는 동안 창이 닫히면 바깥으로 옮긴다.
  useEffect(() => {
    if (!layer) return;
    const leave = () => setLayer(topModal());
    layer.addEventListener("close", leave);
    return () => layer.removeEventListener("close", leave);
  }, [layer]);

  // 창의 움직임과 넘침에 갇히지 않게 맨 위 층으로 띄운다.
  useLayoutEffect(() => {
    const el = hostRef.current;
    if (!el || typeof el.showPopover !== "function") return;
    try {
      if (toast) {
        if (el.matches(":popover-open")) el.hidePopover();
        el.showPopover();
      } else if (el.matches(":popover-open")) {
        el.hidePopover();
      }
    } catch {
      // popover가 지원되지 않거나 분리된 경우 무시한다
    }
  }, [toast, layer]);

  const body = toast && (
    <div
      key={toast.id}
      className="pointer-events-auto flex min-h-12 w-full max-w-[420px] items-center justify-between gap-3 rounded-[8px] bg-fg-neutral py-1 pl-4 pr-1 text-[14px] font-medium text-layer-default shadow-[var(--shadow-floating)]"
    >
      <span className="py-2">{toast.text}</span>
      {toast.action && (
        <button
          type="button"
          onClick={() => {
            setToast(null);
            toast.action?.onClick();
          }}
          className="min-h-11 shrink-0 rounded-[8px] bg-layer-default/15 px-3.5 font-bold hover:bg-layer-default/25"
        >
          {toast.action.label}
        </button>
      )}
    </div>
  );

  const host = (
    <div
      ref={hostRef}
      popover="manual"
      className="keep-bottom pointer-events-none fixed inset-x-4 top-auto bottom-[calc(80px+var(--safe-bottom))] z-50 m-0 w-auto max-w-none overflow-visible border-0 bg-transparent p-0 text-inherit md:bottom-6"
    >
      <div role="status" className="flex w-full justify-center empty:hidden">
        {!toast?.failed && body}
      </div>
      <div role="alert" className="flex w-full justify-center empty:hidden">
        {toast?.failed && body}
      </div>
    </div>
  );

  return (
    <ToastContext.Provider value={show}>
      {children}
      {layer?.isConnected ? createPortal(host, layer) : host}
    </ToastContext.Provider>
  );
}
