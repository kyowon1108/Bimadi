"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { type Place, placeOf, type TabId } from "./places";

/** 공지를 여느라 두고 온 탭의 자리와 누른 줄 */
interface Left {
  y: number;
  row?: Element | null;
}

/** 공지를 보고 돌아오면 보던 자리와 누른 줄로 간다. 나머지는 맨 위부터 보인다. */
export function usePlace(): Place {
  const [place, setPlace] = useState<Place>(placeOf(""));
  const goTo = useRef<Left | null>(null);
  useEffect(() => {
    let now = placeOf(window.location.hash);
    const left = new Map<TabId, Left>();
    const leftAt = ({ tab }: Place): Left => {
      const kept = left.get(tab.id) ?? { y: 0 };
      left.set(tab.id, kept);
      return kept;
    };
    const read = () => {
      const next = placeOf(window.location.hash);
      if (!now.noticeId) leftAt(now).row = document.activeElement;
      const isBack = Boolean(now.noticeId) && !next.noticeId && next.tab === now.tab;
      if (!next.noticeId && !isBack) left.delete(next.tab.id);
      goTo.current = isBack ? leftAt(next) : { y: 0 };
      now = next;
      setPlace(next);
    };
    // 브라우저의 `앞으로`는 주소가 바뀌었다고 알리기 전에 스크롤부터 옮긴다. 옮긴 뒤에 재면 늦다
    const track = () => {
      const at = placeOf(window.location.hash);
      if (!now.noticeId && !at.noticeId && at.tab === now.tab) leftAt(now).y = window.scrollY;
    };
    setPlace(now);
    window.addEventListener("hashchange", read);
    window.addEventListener("scroll", track, { passive: true });
    return () => {
      window.removeEventListener("hashchange", read);
      window.removeEventListener("scroll", track);
    };
  }, []);
  // 바뀐 곳이 그려진 뒤에야 그 높이까지 내릴 수 있다
  useLayoutEffect(() => {
    if (!goTo.current) return;
    const { y, row } = goTo.current;
    goTo.current = null;
    if (row instanceof HTMLElement && row !== document.body) row.focus({ preventScroll: true });
    window.scrollTo(0, y);
  }, [place]);
  return place;
}
