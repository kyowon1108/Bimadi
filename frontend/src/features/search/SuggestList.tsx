"use client";

import { Buildings, FileText, MagnifyingGlass, Question } from "@phosphor-icons/react";
import { useEffect, useRef } from "react";
import type { SuggestItem, SuggestKind } from "@/shared/api/types";
import { splitHighlight, suggestKindLabel } from "./searchUtils";

function SuggestKindIcon({ kind }: { kind: SuggestKind }) {
  const cls = "shrink-0 text-fg-neutral-subtle";
  switch (kind) {
    case "department":
      return <Buildings size={16} aria-hidden className={cls} />;
    case "question":
      return <Question size={16} aria-hidden className={cls} />;
    case "notice":
      return <FileText size={16} aria-hidden className={cls} />;
    default:
      return <MagnifyingGlass size={16} aria-hidden className={cls} />;
  }
}

/** 자동 완성 및 추천 검색어 목록. 본문 위에 떠서 덮고 아래 내용을 밀지 않는다. */
export function SuggestList({
  id,
  optionPrefix,
  items,
  query,
  activeIndex,
  ariaLabel = "자동 완성",
  onHover,
  onPick,
}: {
  id: string;
  optionPrefix: string;
  items: SuggestItem[];
  query: string;
  activeIndex: number;
  ariaLabel?: string;
  onHover: (index: number) => void;
  onPick: (item: SuggestItem) => void;
}) {
  const activeRef = useRef<HTMLLIElement>(null);

  useEffect(() => {
    if (activeIndex < 0) return;
    activeRef.current?.scrollIntoView({ block: "nearest" });
  }, [activeIndex]);

  return (
    <ul
      id={id}
      role="listbox"
      aria-label={ariaLabel}
      className="floating-surface absolute inset-x-0 top-full z-40 mt-1.5 max-h-[min(360px,55dvh)] overflow-y-auto overscroll-contain rounded-[12px] border border-[var(--edge-card-hover)] py-1"
    >
      {items.map((item, idx) => {
        const active = idx === activeIndex;
        const kindText = suggestKindLabel(item.kind);
        const parts = splitHighlight(item.text, query);
        return (
          <li
            key={`${item.kind}-${item.id ?? item.text}-${idx}`}
            ref={active ? activeRef : undefined}
            id={`${optionPrefix}-opt-${idx}`}
            role="option"
            aria-selected={active}
            onMouseDown={(e) => e.preventDefault()}
            onMouseEnter={() => onHover(idx)}
            onClick={() => onPick(item)}
            className={`flex min-h-11 cursor-pointer items-center gap-2.5 px-4 py-2 text-[15px] leading-[1.4] transition-colors duration-150 ${
              active ? "bg-layer-fill-pressed text-fg-neutral" : "text-fg-neutral hover:bg-layer-fill"
            }`}
          >
            <SuggestKindIcon kind={item.kind} />
            <span className="min-w-0 flex-1 truncate">
              {parts.map((part, pIdx) =>
                part.match ? (
                  <strong key={pIdx} className="font-bold text-fg-neutral">
                    {part.text}
                  </strong>
                ) : (
                  <span key={pIdx} className="font-normal text-fg-neutral">
                    {part.text}
                  </span>
                ),
              )}
            </span>
            {kindText && (
              <span className="shrink-0 text-[13px] font-normal text-fg-neutral-subtle">
                {kindText}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
