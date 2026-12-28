"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { guideHref } from "@/features/guide/guideLinks";
import type { GuideRef } from "@/shared/api/types";
import { PRESS_MOTION } from "./detailHelpers";

/** 공지 상세 대상·방법 상자 아래 한 줄 링크(`복학 순서 보기 ›`). 상자를 새로 만들지 않는다. */
export function DetailGuideLink({ guide }: { guide: GuideRef }) {
  return (
    <Link
      href={guideHref(guide.theme, guide.id)}
      className={`group/row -mx-2 flex min-h-11 items-center justify-between gap-2 rounded-[8px] px-2 py-2 text-left text-[15px] font-semibold leading-[1.4] tracking-[-0.02em] text-fg-neutral hover:bg-layer-fill active:bg-layer-fill-pressed ${PRESS_MOTION}`}
    >
      <span className="min-w-0 break-keep [overflow-wrap:anywhere]">
        {guide.tab} 순서 보기
      </span>
      <CaretRight
        size={16}
        weight="bold"
        aria-hidden
        className="shrink-0 text-fg-neutral-subtle transition-colors group-hover/row:text-fg-neutral"
      />
    </Link>
  );
}
