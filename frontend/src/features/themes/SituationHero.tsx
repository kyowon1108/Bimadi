"use client";

import { useState } from "react";
import { formatHeroPeriod } from "@/features/guide/periodFormat";
import type { GuideSituation } from "@/features/guide/types";
import { mascot } from "@/features/notices/sources";
import { MetaLine } from "@/shared/ui/MetaLine";

/** 상황 대표 날짜 카드. 마스코트 바탕색 위에 라벨·큰 말·작은 말과 마스코트를 놓는다. */
export function SituationHero({
  situation,
  today,
  inLink = false,
}: {
  situation: Pick<GuideSituation, "mascot" | "label" | "tab" | "when" | "big" | "small">;
  today: string;
  /** 링크 안에 놓을 때. 칸 이름을 붙이면 낭독기가 날짜를 읽지 않는다 */
  inLink?: boolean;
}) {
  const [failedSrc, setFailedSrc] = useState("");
  const still = mascot(situation.mascot || "academic-1");
  const hasBackdrop = still.backdrop !== "transparent";
  const showImage = Boolean(situation.mascot) && failedSrc !== still.src;
  const { headline, sub } = formatHeroPeriod(
    situation.when,
    today,
    situation.big,
    situation.small,
  );
  const label = situation.label?.trim() ?? "";

  if (!label && !headline && sub.length === 0) return null;
  const Frame = inLink ? "div" : "section";

  return (
    <Frame
      aria-label={inLink ? undefined : label || situation.tab}
      style={hasBackdrop ? { backgroundColor: still.backdrop } : undefined}
      className={`relative flex min-h-[144px] items-center justify-between gap-2 overflow-hidden rounded-[12px] md:min-h-[172px] ${
        hasBackdrop ? "situation-hero" : "bg-layer-fill text-fg-neutral"
      }`}
    >
      <div className="relative z-10 min-w-0 flex-1 py-5 pl-5 pr-2 md:py-7 md:pl-7">
        {label && (
          <p
            className={`break-keep text-[13px] font-semibold leading-[1.4] tracking-[-0.015em] [overflow-wrap:anywhere] ${
              hasBackdrop ? "text-[var(--hero-fg-muted)]" : "text-fg-neutral-muted"
            }`}
          >
            {label}
          </p>
        )}
        {headline && (
          <p className="mt-1.5 break-keep text-[24px] font-bold leading-[1.25] tracking-[-0.025em] tnum [overflow-wrap:anywhere]">
            {headline}
          </p>
        )}
        {sub.length > 0 && (
          <p
            className={`mt-1.5 break-keep text-[13px] leading-[1.45] tracking-[-0.015em] tnum [overflow-wrap:anywhere] ${
              hasBackdrop ? "text-[var(--hero-fg-muted)]" : "text-fg-neutral-muted"
            }`}
          >
            {/* 바탕에 색이 있으면 회색 선이 묻힌다 */}
            <MetaLine parts={sub} rule={hasBackdrop ? "bg-current opacity-30" : undefined} />
          </p>
        )}
      </div>

      {showImage && (
        <div
          aria-hidden
          className="relative h-[132px] w-[112px] shrink-0 self-end overflow-hidden max-[340px]:h-[108px] max-[340px]:w-[88px] sm:h-[148px] sm:w-[132px] md:h-[172px] md:w-[164px]"
        >
          <img
            src={still.src}
            alt=""
            decoding="async"
            onError={() => setFailedSrc(still.src)}
            className="situation-hero-art pointer-events-none h-full w-full select-none object-cover object-bottom"
          />
        </div>
      )}
    </Frame>
  );
}
