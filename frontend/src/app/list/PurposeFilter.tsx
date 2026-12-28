"use client";

import { CaretDown, Check } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { Sheet } from "@/shared/ui/Sheet";
import type { TextTab } from "@/shared/ui/TextTabs";

const DESKTOP_POPOVER_WIDTH = 184;

/**
 * 검색 중 `학과별 ▾` 옆에 놓는 `분류 ▾` 단추.
 * 폰은 아래 시트, 데스크톱(768px부터)은 누른 자리 아래 작은 목록 창으로 연다.
 */
export function PurposeFilter({
  options,
  value,
  onChange,
}: {
  options: readonly TextTab<string>[];
  value: string;
  onChange: (next: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [desktopPopover, setDesktopPopover] = useState(false);
  const [alignRight, setAlignRight] = useState(false);

  const wrapRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const active = value !== "all";
  const selectedOption = options.find((opt) => opt.id === value) ?? options[0];
  const triggerText = active ? selectedOption.label : "분류";

  const close = (restoreFocus = false) => {
    setOpen(false);
    setDesktopPopover(false);
    if (restoreFocus) triggerRef.current?.focus({ preventScroll: true });
  };

  const toggle = () => {
    const isDesktop = window.matchMedia("(min-width: 768px)").matches;
    if (isDesktop) {
      if (open && desktopPopover) {
        close(false);
        return;
      }
      const rect = triggerRef.current?.getBoundingClientRect();
      setAlignRight(Boolean(rect && rect.left + DESKTOP_POPOVER_WIDTH > window.innerWidth - 16));
      setOpen(true);
      setDesktopPopover(true);
    } else {
      setDesktopPopover(false);
      setOpen(true);
    }
  };

  useEffect(() => {
    if (!desktopPopover || !open) return;
    popoverRef.current?.focus({ preventScroll: true });

    const onPointerDown = (e: PointerEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) close(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        close(true);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [desktopPopover, open]);

  const handleSelect = (nextId: string) => {
    close(desktopPopover);
    onChange(nextId);
  };

  return (
    <div ref={wrapRef} className="relative shrink-0">
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`분류: ${selectedOption.label}`}
        onClick={toggle}
        className="pressable inline-flex min-h-11 min-w-11 items-center gap-1 whitespace-nowrap rounded-[8px] px-2 text-[13px] tracking-[-0.015em] transition-colors duration-150 hover:bg-layer-fill"
      >
        <span className={active ? "font-bold text-fg-neutral" : "font-semibold text-fg-neutral-muted"}>
          {triggerText}
        </span>
        <CaretDown size={12} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
      </button>

      {desktopPopover && open && (
        <div
          ref={popoverRef}
          tabIndex={-1}
          role="dialog"
          aria-label="분류"
          className={`floating-surface absolute top-full z-40 mt-1.5 flex w-[184px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-[12px] border border-[var(--edge-card-hover)] p-1.5 ${
            alignRight ? "right-0" : "left-0"
          }`}
        >
          {options.map((opt) => {
            const on = opt.id === value;
            return (
              <button
                key={opt.id}
                type="button"
                aria-pressed={on}
                onClick={() => handleSelect(opt.id)}
                className={`flex min-h-11 w-full items-center justify-between gap-2 rounded-[8px] px-3 py-2 text-start text-[15px] leading-[1.4] transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed ${
                  on ? "font-bold text-fg-neutral" : "font-normal text-fg-neutral"
                }`}
              >
                <span className="min-w-0 flex-1">{opt.label}</span>
                {on && <Check size={16} weight="bold" aria-hidden className="shrink-0" />}
              </button>
            );
          })}
        </div>
      )}

      <Sheet open={!desktopPopover && open} onClose={() => close(false)} title="분류">
        <div className="flex flex-col">
          {options.map((opt) => {
            const on = opt.id === value;
            return (
              <button
                key={opt.id}
                type="button"
                aria-pressed={on}
                onClick={() => handleSelect(opt.id)}
                className={`-mx-3 flex min-h-12 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-start text-[16px] leading-[1.4] transition-[background-color,transform] duration-150 ease-out hover:bg-layer-fill active:scale-[0.98] active:bg-layer-fill-pressed motion-reduce:transition-none motion-reduce:active:scale-100 ${
                  on ? "font-bold text-fg-neutral" : "font-normal text-fg-neutral"
                }`}
              >
                <span className="min-w-0 flex-1">{opt.label}</span>
                {on && <Check size={18} weight="bold" aria-hidden className="shrink-0" />}
              </button>
            );
          })}
        </div>
      </Sheet>
    </div>
  );
}
