"use client";

import { useCallback, useEffect, useState } from "react";
import { RANGE_NAMES, type RangeName, rangeQuery, type TimeRange } from "./adminApi";

const DEFAULT: TimeRange = { last: "1h" };
const KEPT_S = 14 * 86_400;

function readAddress(): TimeRange {
  const params = new URLSearchParams(window.location.search);
  const [from, to] = [Number(params.get("from")), Number(params.get("to"))];
  if (from > 0 && to > from) return { from, to };
  const last = params.get("range");
  return RANGE_NAMES.includes(last as RangeName) ? { last: last as RangeName } : DEFAULT;
}

/** 보는 동안을 주소에 남긴다. 새로고침하거나 뒤로 가도 그대로다. */
export function useTimeRange() {
  const [range, setRange] = useState<TimeRange | null>(null);

  useEffect(() => {
    const read = () => setRange(readAddress());
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, []);

  const choose = useCallback((next: TimeRange) => {
    window.history.pushState(null, "", `?${rangeQuery(next)}${window.location.hash}`);
    setRange(next);
  }, []);

  /** 앞뒤로 옮기거나 두 배로 넓힌다. 기록이 있는 14일 안에서만 움직인다. */
  const move = useCallback(
    (shown: { start: number; end: number }, by: "back" | "forward" | "out") => {
      const now = Math.floor(Date.now() / 1000);
      const width = shown.end - shown.start;
      const shift = by === "back" ? -width / 2 : by === "forward" ? width / 2 : 0;
      const grow = by === "out" ? width / 2 : 0;
      const to = Math.min(Math.round(shown.end + shift + grow), now);
      const from = Math.max(Math.round(shown.start + shift - grow), now - KEPT_S);
      choose({ from: Math.min(from, to - 300), to });
    },
    [choose],
  );

  return { range, choose, move };
}
