import { useSyncExternalStore } from "react";
import { SAVED_COUNT_KEY as KEY } from "@/shared/lib/savedHint";

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** 지난번에 본 찜의 수. 다시 열었을 때 자리를 그만큼 잡아 아래가 밀리지 않게 한다. */
export function rememberSavedCount(count: number): void {
  try {
    const prev = readSavedCount();
    const next = Math.max(0, Math.trunc(count) || 0);
    if (next > 0) window.localStorage.setItem(KEY, String(next));
    else window.localStorage.removeItem(KEY);
    document.documentElement.toggleAttribute("data-saved", next > 0);
    if (prev !== next) {
      for (const fn of listeners) fn();
    }
  } catch {
    // 저장을 막아 둔 브라우저에서는 처음 온 것처럼 자리를 잡는다
  }
}

function readSavedCount(): number {
  try {
    return Number(window.localStorage.getItem(KEY)) || 0;
  } catch {
    return 0;
  }
}

/** 찜 목록을 열기 전에 찜하거나 뺐을 때. 목록을 받으면 정확한 수로 바뀐다. */
export function nudgeSavedCount(by: 1 | -1): void {
  rememberSavedCount(Math.max(0, readSavedCount() + by));
}

export function useLastSavedCount(): number {
  return useSyncExternalStore(subscribe, readSavedCount, () => 0);
}
