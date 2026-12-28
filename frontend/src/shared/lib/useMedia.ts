"use client";

import { useCallback, useSyncExternalStore } from "react";

/** 화면 폭에 따라 다른 것을 그릴 때 쓴다. 모양만 다르면 CSS로 한다. 서버에서 그릴 때는 거짓이다. */
export function useMedia(query: string): boolean {
  const subscribe = useCallback(
    (changed: () => void) => {
      const mq = window.matchMedia(query);
      mq.addEventListener("change", changed);
      return () => mq.removeEventListener("change", changed);
    },
    [query],
  );
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(query).matches,
    () => false,
  );
}
