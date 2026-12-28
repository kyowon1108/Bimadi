"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useId } from "react";
import { questionHref } from "@/features/questions/questionLinks";
import { SectionHead } from "@/shared/ui/SectionHead";
import type { AskedQuestion } from "../themeApi";

/** 가이드 첫 화면 하단의 자주 찾는 질문 세 줄. */
export function AskedQuestionsSection({ items }: { items: readonly AskedQuestion[] }) {
  const headingId = useId();
  if (items.length === 0) return null;

  return (
    <section aria-labelledby={headingId} className="w-full">
      <SectionHead id={headingId} title="자주 찾는 질문" />
      <ul className="divide-y divide-stroke-neutral-muted">
        {items.map((item) => (
          <li key={item.id}>
            <Link
              href={questionHref(item.id)}
              className="pressable -mx-3 flex min-h-[52px] w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-3 text-start transition-colors duration-150 ease-out hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2 motion-reduce:transition-none"
            >
              <span className="min-w-0 flex-1 break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                {item.question}
              </span>
              <CaretRight
                size={16}
                weight="bold"
                aria-hidden
                className="shrink-0 text-fg-neutral-subtle rtl:-scale-x-100"
              />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
