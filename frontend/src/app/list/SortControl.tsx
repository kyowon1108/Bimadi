"use client";

import { CaretDown, Check } from "@phosphor-icons/react";
import { useState } from "react";
import { Sheet } from "@/shared/ui/Sheet";
import type { ListSort } from "./listParams";

const BROWSE_SORTS: { id: ListSort; label: string }[] = [
  { id: "deadline", label: "마감순" },
  { id: "recent", label: "최신순" },
];
const SEARCH_SORTS: { id: ListSort; label: string }[] = [
  { id: "match", label: "정확도순" },
  { id: "deadline", label: "마감순" },
  { id: "recent", label: "최신순" },
];

/**
 * 목록 오른쪽 끝의 정렬과 시기(예정 공지) 컨트롤.
 * 폰(<768px)에서는 정렬을 `마감순 ▾` 하나로 접고 옆에 `예정 공지`를 나란히 둔다.
 * 데스크톱에서는 한 줄에 가로 단추로 펼친다.
 */
export function SortControl({
  sort,
  isSearching,
  isUpcoming = false,
  onChange,
  onToggleUpcoming,
}: {
  sort: ListSort;
  isSearching: boolean;
  isUpcoming?: boolean;
  onChange: (nextSort: ListSort) => void;
  onToggleUpcoming?: () => void;
}) {
  const [sheetOpen, setSheetOpen] = useState(false);
  const options = isSearching ? SEARCH_SORTS : BROWSE_SORTS;
  const activeOption = options.find((opt) => opt.id === sort) ?? options[0];

  return (
    <div className="-mr-2 flex shrink-0 items-center">
      {/* 폰: 정렬은 단추 하나로 접고, 비검색 시 예정 공지를 같은 줄에 둔다 */}
      <div className="flex items-center md:hidden">
        <button
          type="button"
          aria-haspopup="dialog"
          aria-expanded={sheetOpen}
          aria-label={`정렬: ${activeOption.label}`}
          onClick={() => setSheetOpen(true)}
          className={`pressable inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-1 whitespace-nowrap rounded-[8px] px-2 text-[13px] tracking-[-0.015em] hover:bg-layer-fill ${
            isUpcoming ? "font-normal text-fg-neutral-subtle hover:text-fg-neutral" : "font-bold text-fg-neutral"
          }`}
        >
          <span>{activeOption.label}</span>
          <CaretDown size={12} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
        </button>
        {onToggleUpcoming && (
          <>
            <span aria-hidden className="mx-0.5 h-3 w-px shrink-0 bg-stroke-neutral-muted" />
            <button
              type="button"
              aria-pressed={isUpcoming}
              onClick={onToggleUpcoming}
              className={`pressable inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center whitespace-nowrap rounded-[8px] px-2 text-[13px] tracking-[-0.015em] hover:bg-layer-fill ${
                isUpcoming
                  ? "font-bold text-fg-neutral"
                  : "font-normal text-fg-neutral-subtle hover:text-fg-neutral"
              }`}
            >
              예정 공지
            </button>
          </>
        )}
      </div>

      {/* 데스크톱: 같은 줄 오른쪽에 가로 단추 */}
      <div role="group" aria-label="정렬과 시기" className="hidden items-center md:flex">
        {options.map((s) => {
          const active = !isUpcoming && sort === s.id;
          return (
            <button
              key={s.id}
              type="button"
              aria-pressed={active}
              onClick={() => onChange(s.id)}
              className={`pressable min-h-11 min-w-11 whitespace-nowrap rounded-[8px] px-2 text-[13px] tracking-[-0.015em] hover:bg-layer-fill ${
                active
                  ? "font-bold text-fg-neutral"
                  : "font-normal text-fg-neutral-subtle hover:text-fg-neutral"
              }`}
            >
              {s.label}
            </button>
          );
        })}
        {onToggleUpcoming && (
          <>
            <span aria-hidden className="mx-1 h-3 w-px shrink-0 bg-stroke-neutral-muted" />
            <button
              type="button"
              aria-pressed={isUpcoming}
              onClick={onToggleUpcoming}
              className={`pressable min-h-11 min-w-11 whitespace-nowrap rounded-[8px] px-2 text-[13px] tracking-[-0.015em] hover:bg-layer-fill ${
                isUpcoming
                  ? "font-bold text-fg-neutral"
                  : "font-normal text-fg-neutral-subtle hover:text-fg-neutral"
              }`}
            >
              예정 공지
            </button>
          </>
        )}
      </div>

      <Sheet open={sheetOpen} onClose={() => setSheetOpen(false)} title="정렬">
        <div className="flex flex-col">
          {options.map((opt) => {
            const on = !isUpcoming && sort === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                aria-pressed={on}
                onClick={() => {
                  setSheetOpen(false);
                  onChange(opt.id);
                }}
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
