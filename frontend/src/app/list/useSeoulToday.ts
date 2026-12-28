"use client";

import { useEffect, useState } from "react";
import { todayInSeoul } from "@/shared/lib/format";

const KST_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;
const MIDNIGHT_BUFFER_MS = 50;

/** 다음 한국 시간 자정(00:00:00.050 KST)까지 남은 밀리초. 한국은 서머타임이 없어 UTC+9 고정이다. */
function msUntilNextSeoulMidnight(nowMs = Date.now()): number {
  const kstMs = nowMs + KST_OFFSET_MS;
  const elapsed = ((kstMs % DAY_MS) + DAY_MS) % DAY_MS;
  return DAY_MS - elapsed + MIDNIGHT_BUFFER_MS;
}

/**
 * 한국 시간 기준 오늘 날짜(YYYY-MM-DD).
 * 자정이 지나거나 탭이 백그라운드에서 다시 열릴 때 날짜가 바뀌면 상태를 갱신한다.
 */
export function useSeoulToday(): string {
  const [today, setToday] = useState(() => todayInSeoul());

  useEffect(() => {
    let timerId: number | null = null;

    const scheduleNext = () => {
      if (timerId !== null) window.clearTimeout(timerId);
      timerId = window.setTimeout(() => {
        setToday(todayInSeoul());
        scheduleNext();
      }, msUntilNextSeoulMidnight());
    };

    const sync = () => {
      const next = todayInSeoul();
      setToday((prev) => (prev === next ? prev : next));
      scheduleNext();
    };

    const onVisibility = () => {
      if (document.visibilityState === "visible") sync();
    };

    sync();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("focus", sync);
    return () => {
      if (timerId !== null) window.clearTimeout(timerId);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("focus", sync);
    };
  }, []);

  return today;
}
