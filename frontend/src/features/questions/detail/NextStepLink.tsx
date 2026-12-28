"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { guideHref } from "@/features/guide/guideLinks";
import type { QuestionGuide } from "@/shared/api/types";
import { questionHref } from "../questionLinks";

/** 답 화면에서 이어지는 다음 단계 링크(`휴학 순서 2 / 3`, `다음: 환불 계좌 등록`). */
export function NextStepLink({ guide }: { guide: QuestionGuide | null | undefined }) {
  if (!guide?.next) return null;

  const nextTitle = guide.next.title?.trim() ?? "";
  if (!nextTitle) return null;

  const href = guide.next.question?.trim()
    ? questionHref(guide.next.question.trim())
    : guideHref(guide.theme, guide.id);

  const progress =
    guide.step > 0 && guide.steps > 0
      ? `${guide.tab} 순서 ${guide.step} / ${guide.steps}`
      : `${guide.tab} 순서`;

  return (
    <Link
      href={href}
      className="pressable group/next flex min-h-[60px] w-full items-center justify-between gap-3 rounded-[8px] border border-stroke-neutral-muted bg-layer-fill px-4 py-3.5 text-left transition-colors duration-150 hover:bg-layer-fill-pressed"
    >
      <span className="min-w-0 flex-1">
        <span className="block break-keep text-[13px] font-normal leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted tnum [overflow-wrap:anywhere]">
          {progress}
        </span>
        <span className="mt-0.5 block break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
          다음: {nextTitle}
        </span>
      </span>
      <CaretRight
        size={16}
        weight="bold"
        aria-hidden
        className="shrink-0 text-fg-neutral-subtle transition-colors duration-150 group-hover/next:text-fg-neutral"
      />
    </Link>
  );
}
