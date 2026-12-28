"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

const MIN_GAP = 80; // 주소창이 접히는 움직임보다 크고 키보드보다 작다
const SETTLE_MS = [80, 400, 900];

function isTyping(): boolean {
  const el = document.activeElement;
  return el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && el.type !== "checkbox" && el.type !== "radio");
}

/**
 * iOS는 키보드를 닫은 뒤에도 화면이 줄어든 줄 알고 `fixed` 요소를 가운데에 남겨 둘 때가 있다.
 * 키보드가 닫히면 스크롤을 1px 움직였다 되돌려 자리를 다시 잡게 하고,
 * 그래도 남은 틈은 `--bottom-drop`으로 내린다. 아래에 붙는 것은 모두 이 값을 쓴다.
 */
export function KeepBottomInPlace() {
  const pathname = usePathname();
  const probeRef = useRef<HTMLDivElement>(null);
  const settleRef = useRef<() => void>(() => {});

  useEffect(() => {
    const vv = window.visualViewport;
    const root = document.documentElement;
    if (!vv || !window.matchMedia("(pointer: coarse)").matches) return;
    let timers: number[] = [];
    let drop = 0;
    let typed = false; // 키보드를 열지 않았으면 손대지 않는다. 구르던 스크롤이 멈춘다

    const gap = () => {
      const probe = probeRef.current;
      if (!probe || isTyping() || Math.abs(vv.scale - 1) > 0.01) return 0;
      const found = Math.round(vv.offsetTop + vv.height - probe.getBoundingClientRect().bottom);
      return found > MIN_GAP ? found : 0;
    };
    const place = () => {
      const next = gap();
      if (next === drop) return;
      drop = next;
      if (next) root.style.setProperty("--bottom-drop", `${next}px`);
      else root.style.removeProperty("--bottom-drop");
    };
    const nudge = () => {
      if (isTyping()) return;
      const y = window.scrollY;
      window.scrollTo({ top: y + (y > 0 ? -1 : 1), behavior: "instant" });
      window.requestAnimationFrame(() => window.scrollTo({ top: y, behavior: "instant" }));
    };
    const settle = () => {
      if (!typed) return;
      typed = false;
      timers.forEach((t) => window.clearTimeout(t));
      timers = SETTLE_MS.map((ms, i) =>
        window.setTimeout(() => {
          if (i < 2) nudge();
          place();
        }, ms),
      );
    };
    settleRef.current = settle;

    const onFocusIn = () => {
      if (isTyping()) typed = true;
    };
    const onScroll = () => {
      if (drop) place();
    };
    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("focusout", settle);
    vv.addEventListener("resize", place);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      timers.forEach((t) => window.clearTimeout(t));
      settleRef.current = () => {};
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("focusout", settle);
      vv.removeEventListener("resize", place);
      window.removeEventListener("scroll", onScroll);
      root.style.removeProperty("--bottom-drop");
    };
  }, []);

  // 검색어를 치다가 결과를 누르면 입력칸이 초점을 잃었다는 소식 없이 사라진다.
  const firstRef = useRef(true);
  useEffect(() => {
    if (firstRef.current) firstRef.current = false;
    else settleRef.current();
  }, [pathname]);

  return <div ref={probeRef} aria-hidden className="pointer-events-none invisible fixed bottom-0 left-0 h-0 w-0" />;
}
