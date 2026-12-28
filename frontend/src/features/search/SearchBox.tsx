"use client";

import { MagnifyingGlass, X } from "@phosphor-icons/react";
import { type KeyboardEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { api } from "@/shared/api/client";
import type { SuggestItem, SuggestKind } from "@/shared/api/types";
import { BUTTON_ICON } from "@/shared/ui/buttons";
import { SuggestList } from "./SuggestList";

const SUGGEST_DEBOUNCE_MS = 150;

export interface SearchBoxProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit?: (value: string) => void;
  onPick?: (item: SuggestItem) => void;
  label: string;
  placeholder?: string;
  autoFocus?: boolean;
  /** 지우기(X) 단추를 눌렀을 때 빈 검색어로 onSubmit까지 부를지 여부 */
  clearSubmits?: boolean;
  kinds?: SuggestKind[];
  /** 입력칸을 눌렀는데 비어 있을 때 추천 목록에 보여 줄 검색어 */
  quickSearches?: readonly string[];
  className?: string;
}

/**
 * 공지와 질문이 함께 쓰는 검색창 + 자동 완성(WAI-ARIA combobox/listbox).
 * 입력 150ms 뒤 서버에 묻고, 검색어는 기기나 서버에 남기지 않는다.
 */
export function SearchBox({
  value,
  onChange,
  onSubmit,
  onPick,
  label,
  placeholder,
  autoFocus = false,
  clearSubmits = true,
  kinds,
  quickSearches,
  className = "",
}: SearchBoxProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const composingRef = useRef(false);
  const suppressedQueryRef = useRef<string | null>(null);
  const suggestTimerRef = useRef<number | null>(null);
  const suggestAbortRef = useRef<AbortController | null>(null);
  const listboxId = useId();
  const optionPrefix = useId();

  const [focused, setFocused] = useState(false);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<SuggestItem[]>([]);
  const [activeIndex, setActiveIndex] = useState(-1);

  useEffect(() => {
    if (autoFocus) inputRef.current?.focus();
  }, [autoFocus]);

  const quickItems = useMemo<SuggestItem[]>(
    () => (quickSearches ?? []).map((text) => ({ text, kind: "word" })),
    [quickSearches],
  );

  const kindsKey = kinds ? kinds.join(",") : "";
  const trimmed = value.trim();
  const showingQuick = !trimmed && quickItems.length > 0;
  const visibleItems = showingQuick ? quickItems : items;
  const isOpen = open && focused && visibleItems.length > 0;

  const cancelPendingSuggest = useCallback(() => {
    if (suggestTimerRef.current !== null) {
      window.clearTimeout(suggestTimerRef.current);
      suggestTimerRef.current = null;
    }
    suggestAbortRef.current?.abort();
    suggestAbortRef.current = null;
  }, []);

  // 입력 150ms 뒤 자동 완성 조회 (kinds를 서버에 그대로 넘겨 서버가 8개를 채우게 한다)
  useEffect(() => {
    cancelPendingSuggest();
    if (!focused) {
      setItems([]);
      setOpen(false);
      setActiveIndex(-1);
      return;
    }
    if (!trimmed) {
      setItems([]);
      setActiveIndex(-1);
      setOpen(quickItems.length > 0 && suppressedQueryRef.current !== "");
      return;
    }
    if (suppressedQueryRef.current === trimmed) {
      return;
    }

    const controller = new AbortController();
    suggestAbortRef.current = controller;
    suggestTimerRef.current = window.setTimeout(async () => {
      suggestTimerRef.current = null;
      try {
        const res = await api.suggest(trimmed, controller.signal, kinds ?? []);
        if (controller.signal.aborted) return;
        const next = Array.isArray(res?.items) ? res.items : [];
        setItems(next);
        setOpen(next.length > 0);
        setActiveIndex(-1);
      } catch {
        if (!controller.signal.aborted) {
          setItems([]);
          setOpen(false);
          setActiveIndex(-1);
        }
      }
    }, SUGGEST_DEBOUNCE_MS);

    return cancelPendingSuggest;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cancelPendingSuggest, focused, trimmed, kindsKey, quickItems.length]);

  useEffect(() => {
    if (!isOpen) return;
    const onPointerDown = (e: PointerEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) {
        setOpen(false);
        setActiveIndex(-1);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [isOpen]);

  const closeList = useCallback(() => {
    setOpen(false);
    setActiveIndex(-1);
  }, []);

  const handlePick = useCallback(
    (item: SuggestItem) => {
      cancelPendingSuggest();
      suppressedQueryRef.current = item.text.trim();
      setItems([]);
      closeList();
      if (onPick) {
        onPick(item);
      } else {
        onChange(item.text);
        onSubmit?.(item.text);
      }
    },
    [cancelPendingSuggest, closeList, onChange, onPick, onSubmit],
  );

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (composingRef.current || e.nativeEvent.isComposing || e.keyCode === 229) return;

    if (e.key === "ArrowDown") {
      if (visibleItems.length === 0) return;
      e.preventDefault();
      if (!isOpen) {
        setOpen(true);
        setActiveIndex(0);
      } else {
        setActiveIndex((prev) => (prev + 1 >= visibleItems.length ? 0 : prev + 1));
      }
      return;
    }

    if (e.key === "ArrowUp") {
      if (visibleItems.length === 0) return;
      e.preventDefault();
      if (!isOpen) {
        setOpen(true);
        setActiveIndex(visibleItems.length - 1);
      } else {
        setActiveIndex((prev) => (prev <= 0 ? visibleItems.length - 1 : prev - 1));
      }
      return;
    }

    if (e.key === "Escape") {
      if (isOpen) {
        e.preventDefault();
        e.stopPropagation();
        cancelPendingSuggest();
        closeList();
      }
      return;
    }

    if (e.key === "Enter") {
      e.preventDefault();
      cancelPendingSuggest();
      if (isOpen && activeIndex >= 0 && visibleItems[activeIndex]) {
        handlePick(visibleItems[activeIndex]);
      } else {
        suppressedQueryRef.current = trimmed;
        closeList();
        onSubmit?.(trimmed);
      }
    }
  };

  const activeOptionId = isOpen && activeIndex >= 0 ? `${optionPrefix}-opt-${activeIndex}` : undefined;

  return (
    <div ref={wrapRef} className={`relative w-full ${className}`}>
      <MagnifyingGlass
        size={20}
        aria-hidden
        className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-fg-neutral-subtle"
      />
      <input
        ref={inputRef}
        type="search"
        role="combobox"
        autoComplete="off"
        autoFocus={autoFocus}
        value={value}
        aria-label={label}
        aria-autocomplete="list"
        aria-expanded={isOpen}
        aria-controls={isOpen ? listboxId : undefined}
        aria-activedescendant={activeOptionId}
        placeholder={placeholder}
        onFocus={() => {
          setFocused(true);
          if (showingQuick && suppressedQueryRef.current !== "") {
            setOpen(true);
          } else if (items.length > 0 && suppressedQueryRef.current !== trimmed) {
            setOpen(true);
          }
        }}
        onClick={() => {
          if (showingQuick && !isOpen) {
            suppressedQueryRef.current = null;
            setOpen(true);
          }
        }}
        onBlur={(e) => {
          if (wrapRef.current?.contains(e.relatedTarget as Node | null)) return;
          setFocused(false);
          if (!trimmed) suppressedQueryRef.current = null;
          closeList();
        }}
        onCompositionStart={() => { composingRef.current = true; }}
        onCompositionEnd={() => { composingRef.current = false; }}
        onChange={(e) => {
          suppressedQueryRef.current = null;
          onChange(e.target.value);
        }}
        onKeyDown={handleKeyDown}
        className={`field h-[52px] w-full rounded-[8px] pl-11 text-[16px] text-fg-neutral transition-colors duration-150 placeholder:text-fg-neutral-subtle hover:bg-layer-fill-pressed ${
          value ? "pr-12" : "pr-4"
        }`}
      />
      {value && (
        <button
          type="button"
          aria-label="검색어 지우기"
          onClick={() => {
            cancelPendingSuggest();
            suppressedQueryRef.current = "";
            setItems([]);
            closeList();
            onChange("");
            if (clearSubmits) onSubmit?.("");
            inputRef.current?.focus();
          }}
          className={`${BUTTON_ICON} pressable absolute right-1 top-1/2 -translate-y-1/2`}
        >
          <X size={16} weight="bold" aria-hidden />
        </button>
      )}

      {isOpen && (
        <SuggestList
          id={listboxId}
          optionPrefix={optionPrefix}
          items={visibleItems}
          query={trimmed}
          activeIndex={activeIndex}
          ariaLabel={showingQuick ? "추천 검색어" : "자동 완성"}
          onHover={setActiveIndex}
          onPick={handlePick}
        />
      )}
    </div>
  );
}
