"use client";

import { WarningCircle } from "@phosphor-icons/react";
import { useId } from "react";
import { RichInline } from "@/features/questions/detail/RichText";
import { SectionHead } from "@/shared/ui/SectionHead";
import type { RichSegment } from "./types";

/** 놓치면 곤란한 주의 사항. 제목을 비우면 단추 바로 아래에 놓는 짧은 주의 줄로 그린다. */
export function GuideWarnings({
  items,
  title = "주의사항",
  prominent = false,
}: {
  items: readonly RichSegment[][];
  title?: string;
  /** 날짜 카드와 단추 바로 아래에 놓는 돌이킬 수 없는 주의 */
  prominent?: boolean;
}) {
  const headingId = useId();
  const visible = items.filter((segs) => Array.isArray(segs) && segs.some(([text]) => text.trim()));
  if (visible.length === 0) return null;

  const trimmedTitle = title.trim();
  const list = (
    <ul className={prominent ? "flex flex-col gap-2" : "divide-y divide-stroke-neutral-muted"}>
      {visible.map((segs, idx) => (
        <li
          key={idx}
          className={
            prominent
              ? "flex items-start gap-2 text-[14px] leading-[1.5] text-fg-neutral"
              : "flex items-start gap-2.5 py-3.5 first:pt-2 last:pb-1"
          }
        >
          <WarningCircle
            size={prominent ? 16 : 18}
            weight="fill"
            aria-hidden
            className={`mt-[3px] shrink-0 ${prominent ? "text-fg-neutral" : "text-fg-neutral-muted"}`}
          />
          <span
            className={`min-w-0 flex-1 break-keep [overflow-wrap:anywhere] ${
              prominent ? "text-[14px] leading-[1.5] text-fg-neutral" : "text-[15px] leading-[1.5] text-fg-neutral-muted"
            }`}
          >
            <RichInline segments={segs} linkUrls />
          </span>
        </li>
      ))}
    </ul>
  );

  if (!trimmedTitle) {
    return list;
  }

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title={trimmedTitle} />
      {list}
    </section>
  );
}
