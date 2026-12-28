"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useSeoulToday } from "@/app/list/useSeoulToday";
import { guideHref } from "@/features/guide/guideLinks";
import { nowInSeoul } from "@/shared/lib/format";
import { GuideLead } from "../GuideLead";
import type { LeadSituation } from "../themeApi";
import { formatLeadRowWhen, leadRowLabel } from "./guideHomeModel";

/** 지금 때에 맞는 상황. 대표 카드 하나와 그 아래 한 줄짜리 둘까지. */
export function NowLeadsSection({
  primary,
  more,
}: {
  primary: LeadSituation | null;
  more: readonly LeadSituation[];
}) {
  // 자정이 지나면 날짜와 빨간 표시를 다시 계산한다
  useSeoulToday();
  if (!primary) return null;
  const now = nowInSeoul();

  return (
    <section aria-label="지금 때에 맞는 상황" className="w-full">
      <GuideLead lead={primary} />
      {more.length > 0 && (
        <ul className="mt-1 divide-y divide-stroke-neutral-muted">
          {more.map((item) => {
            const when = formatLeadRowWhen(item, now);
            return (
              <li key={`${item.theme}:${item.id}`}>
                <Link
                  href={guideHref(item.theme, item.id)}
                  className="pressable -mx-3 flex min-h-11 w-[calc(100%+24px)] items-center justify-between gap-3 rounded-[8px] px-3 py-2.5 text-start transition-colors duration-150 ease-out hover:bg-layer-fill active:bg-layer-fill-pressed focus-visible:-outline-offset-2 motion-reduce:transition-none"
                >
                  <span className="min-w-0 flex-1 truncate text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral">
                    {leadRowLabel(item)}
                  </span>
                  <span className="flex shrink-0 items-center gap-1.5">
                    {when.text && (
                      <span
                        className={`whitespace-nowrap text-[13px] leading-[1.4] tnum ${
                          when.urgent ? "font-bold text-fg-critical" : "text-fg-neutral-muted"
                        }`}
                      >
                        {when.text}
                      </span>
                    )}
                    <CaretRight
                      size={16}
                      weight="bold"
                      aria-hidden
                      className="shrink-0 text-fg-neutral-subtle rtl:-scale-x-100"
                    />
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
