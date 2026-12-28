"use client";

import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

const ARROW =
  "absolute top-[100px] z-20 hidden h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-layer-floating text-fg-neutral shadow-[var(--shadow-floating)] [@media(hover:hover)]:group-hover/shelf:flex [[data-kbd]_&]:group-focus-within/shelf:flex aria-disabled:opacity-40";

/** 공지를 열었다 돌아왔을 때 보던 자리. 새로고침하면 처음부터다. */
const kept = new Map<string, number>();

/** 포스터를 옆으로 넘기는 한 줄. 화살표는 마우스를 올렸을 때만 보인다. `keep`을 주면 돌아왔을 때 자리를 되살린다. */
export function PosterShelf({
  label,
  keep = "",
  children,
}: {
  label: string;
  keep?: string;
  children: ReactNode;
}) {
  const track = useRef<HTMLUListElement>(null);
  const [edge, setEdge] = useState({ start: true, end: true });

  const measure = useCallback(() => {
    const el = track.current;
    if (!el) return;
    const start = el.scrollLeft <= 4;
    const end = el.scrollLeft + el.clientWidth >= el.scrollWidth - 4;
    setEdge((prev) => (prev.start === start && prev.end === end ? prev : { start, end }));
  }, []);

  useEffect(() => {
    const el = track.current;
    if (!el) return;
    if (keep) el.scrollLeft = kept.get(keep) ?? 0;
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    return () => seen.disconnect();
  }, [keep, measure]);

  const move = (way: 1 | -1) => {
    const el = track.current;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el?.scrollBy({ left: way * el.clientWidth * 0.85, behavior: calm ? "auto" : "smooth" });
  };

  return (
    <div className="group/shelf relative">
      <ul
        ref={track}
        aria-label={label}
        onScroll={(e) => {
          if (keep) kept.set(keep, e.currentTarget.scrollLeft);
          measure();
        }}
        className="no-scrollbar flex snap-x scroll-px-5 gap-3 overflow-x-auto px-5 md:scroll-px-10 md:gap-5 md:px-10 [&>li]:shrink-0 [&>li]:snap-start"
      >
        {children}
      </ul>
      {/* 끝에 닿아도 단추를 없애지 않는다. 누르던 초점이 사라진다 */}
      {!(edge.start && edge.end) && (
        <>
          <button
            type="button"
            aria-disabled={edge.start}
            onClick={() => !edge.start && move(-1)}
            aria-label={`${label} 이전`}
            className={`${ARROW} left-3`}
          >
            <CaretLeft size={20} aria-hidden />
          </button>
          <button
            type="button"
            aria-disabled={edge.end}
            onClick={() => !edge.end && move(1)}
            aria-label={`${label} 다음`}
            className={`${ARROW} right-3`}
          >
            <CaretRight size={20} aria-hidden />
          </button>
        </>
      )}
    </div>
  );
}
