"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { guideHref } from "@/features/guide/guideLinks";
import { mascot } from "@/features/notices/sources";
import { MascotArt } from "@/shared/ui/MascotArt";
import type { SearchSituationItem } from "./searchApi";
import { situationDateDisplay } from "./searchUtils";

/** 질문 탭 맨 위에 한 줄씩 놓는 가이드 상황 안내(최대 2줄). */
export function SituationRow({ item }: { item: SearchSituationItem }) {
  const still = mascot(item.mascot || "academic-1");
  const { due, urgent, date } = situationDateDisplay(item);

  return (
    <Link
      href={guideHref(item.theme, item.id)}
      className="pressable group/sit flex min-h-[54px] w-full items-center justify-between gap-3 py-2.5 text-start [[data-kbd]_&]:focus-visible:outline [[data-kbd]_&]:focus-visible:outline-2 [[data-kbd]_&]:focus-visible:outline-stroke-brand-solid"
    >
      <span
        className="cover relative block size-10 shrink-0 overflow-hidden rounded-[6px]"
        style={{ backgroundColor: still.backdrop }}
      >
        <MascotArt src={still.src} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[15px] font-medium leading-[1.35] tracking-[-0.02em] text-fg-neutral">
          {item.tab}
        </span>
        {(due || date) && (
          <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted tnum">
            {due && (
              <span className={urgent ? "font-bold text-fg-critical" : "font-bold text-fg-neutral"}>
                {due}
              </span>
            )}
            {date && <span>{date}</span>}
          </span>
        )}
      </span>
      <CaretRight
        size={16}
        weight="bold"
        aria-hidden
        className="shrink-0 translate-x-px text-fg-neutral-subtle transition-colors duration-150 group-hover/sit:text-fg-neutral"
      />
    </Link>
  );
}
