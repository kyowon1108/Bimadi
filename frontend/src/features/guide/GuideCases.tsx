"use client";

import { CaretDown, CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useId, useState } from "react";
import { RichInline } from "@/features/questions/detail/RichText";
import { questionHref } from "@/features/questions/questionLinks";
import { SectionHead } from "@/shared/ui/SectionHead";
import type { GuideCaseItem } from "./types";

/** 예외 상황 목록. 누르면 그 자리에서 펴지며 한 번에 여러 개를 펼 수 있다. */
export function GuideCases({
  items,
  title = "상황별 안내",
}: {
  items: readonly GuideCaseItem[];
  title?: string;
}) {
  const headingId = useId();
  const listId = useId();
  const [opened, setOpened] = useState<ReadonlySet<number>>(() => new Set());

  const visible = items.filter((item) => Boolean(item.if?.trim()));
  if (visible.length === 0) return null;

  const toggle = (idx: number) => {
    setOpened((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const trimmedTitle = title.trim();

  return (
    <section aria-labelledby={trimmedTitle ? headingId : undefined}>
      {trimmedTitle && <SectionHead id={headingId} title={trimmedTitle} />}
      <div className="divide-y divide-stroke-neutral-muted">
        {visible.map((item, idx) => {
          const isOpen = opened.has(idx);
          const panelId = `${listId}-panel-${idx}`;
          const questionId = item.question?.trim() ?? "";

          return (
            <div key={`${item.if}-${idx}`}>
              <button
                type="button"
                aria-expanded={isOpen}
                aria-controls={panelId}
                onClick={() => toggle(idx)}
                className="pressable -mx-3 flex min-h-[52px] w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3.5 text-start transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2"
              >
                <span className="min-w-0 flex-1 break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                  {item.if}
                </span>
                <CaretDown
                  size={16}
                  weight="bold"
                  aria-hidden
                  className={`shrink-0 text-fg-neutral-subtle transition-transform duration-200 motion-reduce:transition-none ${
                    isOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {isOpen && (
                <div id={panelId} className="pb-4 pt-0.5">
                  <p className="break-keep text-[15px] leading-[1.55] text-fg-neutral-muted [overflow-wrap:anywhere]">
                    <RichInline segments={item.then} linkUrls />
                  </p>
                  {questionId && (
                    <Link
                      href={questionHref(questionId)}
                      className="pressable -ml-2 mt-1 inline-flex min-h-11 items-center gap-0.5 rounded-[8px] px-2 text-[13px] font-semibold text-fg-neutral hover:bg-layer-fill"
                    >
                      <span>자세히</span>
                      <CaretRight size={14} weight="bold" aria-hidden className="text-fg-neutral-subtle" />
                    </Link>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
