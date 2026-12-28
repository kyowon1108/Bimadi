"use client";

import { type RefObject, useEffect, useState } from "react";

/** 본문 제목이 상단 막대 위로 지나갔을 때만 막대 제목을 보여 준다. */
export function useStickyBarTitle(
  titleRef: RefObject<HTMLHeadingElement | null>,
  key: string | undefined,
  title: string | undefined,
  onBarTitleChange: (title: string) => void,
): void {
  const [hiddenAbove, setHiddenAbove] = useState(false);

  useEffect(() => {
    setHiddenAbove(false);
    const target = titleRef.current;
    if (!target || !key || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (!entry) return;
        setHiddenAbove(!entry.isIntersecting && entry.boundingClientRect.top < 56);
      },
      { rootMargin: "-56px 0px 0px 0px", threshold: 0 },
    );
    observer.observe(target);
    return () => observer.disconnect();
  }, [key, titleRef]);

  useEffect(() => {
    onBarTitleChange(hiddenAbove && title ? title : "");
    return () => onBarTitleChange("");
  }, [hiddenAbove, onBarTitleChange, title]);
}
