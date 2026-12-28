"use client";

import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import type { MouseEvent } from "react";
import { isPlainClick, pushAddress } from "@/shared/lib/addressOnly";

function pageWindow(current: number, total: number, size: number): [number, number] {
  if (total <= size) return [1, total];
  const half = Math.floor(size / 2);
  let start = current - half;
  let end = start + size - 1;
  if (start < 1) {
    start = 1;
    end = size;
  } else if (end > total) {
    end = total;
    start = total - size + 1;
  }
  return [start, end];
}

const ARROW_BASE = "inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-[8px]";
const PAGE_BASE =
  "h-11 w-11 shrink-0 items-center justify-center rounded-[8px] text-[15px] leading-none tracking-[-0.015em] tnum";

/**
 * 가운데 정렬 쪽 번호(`‹ 1 2 3 4 5 ›`). 테두리와 상자 없이 숫자와 밑줄만 쓴다.
 * 360px 미만에서는 3개, 360px부터는 5개 숫자를 보여 주고 한 쪽뿐이면 숨긴다.
 */
export function Pagination({
  page,
  totalPages,
  hrefFor,
  onNavigate,
}: {
  page: number;
  totalPages: number;
  hrefFor: (targetPage: number) => string;
  onNavigate?: (targetPage: number) => void;
}) {
  if (totalPages <= 1) return null;

  const current = Math.min(Math.max(1, page), totalPages);
  const [wideStart, wideEnd] = pageWindow(current, totalPages, 5);
  const [narrowStart, narrowEnd] = pageWindow(current, totalPages, 3);
  const pages: number[] = [];
  for (let p = wideStart; p <= wideEnd; p += 1) pages.push(p);

  const handleLinkClick = (e: MouseEvent<HTMLAnchorElement>, targetPage: number) => {
    if (!isPlainClick(e)) return;
    e.preventDefault();
    // 먼저 위로 올려야 뒤로 왔을 때 앞쪽의 맨 위가 보인다
    onNavigate?.(targetPage);
    if (targetPage !== current) pushAddress(hrefFor(targetPage));
  };

  return (
    <nav
      aria-label="쪽 번호"
      className="flex flex-wrap items-center justify-center gap-0.5 pt-2 sm:gap-1"
    >
      {current > 1 ? (
        <Link
          href={hrefFor(current - 1)}
          aria-label="이전 쪽"
          onClick={(e) => handleLinkClick(e, current - 1)}
          className={`${ARROW_BASE} pressable text-fg-neutral-muted transition-colors duration-150 hover:text-fg-neutral`}
        >
          <CaretLeft size={18} weight="bold" aria-hidden />
        </Link>
      ) : (
        <span
          aria-disabled="true"
          aria-label="이전 쪽"
          className={`${ARROW_BASE} text-fg-neutral-subtle opacity-35`}
        >
          <CaretLeft size={18} weight="bold" aria-hidden />
        </span>
      )}

      {pages.map((p) => {
        const isCurrent = p === current;
        const inNarrow = p >= narrowStart && p <= narrowEnd;
        const visibility = inNarrow ? "inline-flex" : "hidden min-[360px]:inline-flex";
        return (
          <Link
            key={p}
            href={hrefFor(p)}
            aria-current={isCurrent ? "page" : undefined}
            onClick={(e) => handleLinkClick(e, p)}
            className={`${PAGE_BASE} ${visibility} pressable transition-colors duration-150 ${
              isCurrent
                ? "font-bold text-fg-neutral underline decoration-2 underline-offset-[6px]"
                : "font-normal text-fg-neutral-subtle hover:text-fg-neutral"
            }`}
          >
            {p}
          </Link>
        );
      })}

      {current < totalPages ? (
        <Link
          href={hrefFor(current + 1)}
          aria-label="다음 쪽"
          onClick={(e) => handleLinkClick(e, current + 1)}
          className={`${ARROW_BASE} pressable text-fg-neutral-muted transition-colors duration-150 hover:text-fg-neutral`}
        >
          <CaretRight size={18} weight="bold" aria-hidden />
        </Link>
      ) : (
        <span
          aria-disabled="true"
          aria-label="다음 쪽"
          className={`${ARROW_BASE} text-fg-neutral-subtle opacity-35`}
        >
          <CaretRight size={18} weight="bold" aria-hidden />
        </span>
      )}
    </nav>
  );
}
