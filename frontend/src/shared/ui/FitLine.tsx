"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { fitCandidates } from "@/shared/lib/fitLine";
import { MetaLine } from "./MetaLine";

const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * 줄이 바뀌지 않는 한 줄. 다 안 들면 `…`으로 자르지 않고 뒤 칸부터 통째로 뺀다.
 * 비어도 줄 높이는 지킨다. 카드의 높이가 내용에 따라 달라지지 않는다.
 */
export function FitLine({ parts, className = "" }: { parts: readonly string[]; className?: string }) {
  const key = parts.join("\u0001");
  // 글자가 같으면 같은 후보다
  const candidates = useMemo(() => fitCandidates(parts), [key]);
  const ref = useRef<HTMLParagraphElement>(null);
  const [at, setAt] = useState({ key, index: 0 });
  const index = at.key === key ? at.index : 0;

  useBeforePaint(() => {
    const el = ref.current;
    if (!el) return;
    if (el.scrollWidth > el.clientWidth + 1 && index < candidates.length - 1) {
      setAt({ key, index: index + 1 });
    }
  });

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measureAgain = () => setAt({ key, index: 0 });
    // 칸이 좁아지거나 글자를 키우면 크기가 바뀐다. 줄 높이가 글자를 따라간다
    const size = () => `${el.clientWidth}x${el.clientHeight}`;
    let last = size();
    const observer = new ResizeObserver(() => {
      if (size() === last) return;
      last = size();
      measureAgain();
    });
    observer.observe(el);
    // 글꼴이 늦게 오면 칸은 그대로인데 글자만 넓어진다
    document.fonts?.addEventListener("loadingdone", measureAgain);
    return () => {
      observer.disconnect();
      document.fonts?.removeEventListener("loadingdone", measureAgain);
    };
  }, [key]);

  return (
    <p ref={ref} className={`overflow-hidden whitespace-nowrap ${className}`}>
      {candidates[index]?.length ? <MetaLine parts={candidates[index]} oneLine /> : "\u00a0"}
    </p>
  );
}
