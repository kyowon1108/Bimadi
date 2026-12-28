"use client";

import { createContext, useContext, useSyncExternalStore } from "react";

export interface CursorState {
  /** 고른 점. 모든 그래프가 같은 때를 가리킨다 */
  at: number | null;
  /** 고르는 중인 그래프. 말풍선은 여기에만 뜬다 */
  panel: string | null;
  /** 끌기 시작한 점 */
  from: number | null;
}

const NOTHING: CursorState = { at: null, panel: null, from: null };

/** React 바깥에 둔다. 마우스가 움직일 때마다 스무 개의 그래프를 다시 그리지 않기 위해서다. */
export class CursorStore {
  private state = NOTHING;
  private readonly listeners = new Set<() => void>();

  readonly get = (): CursorState => this.state;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  set(next: Partial<CursorState>): void {
    const state = { ...this.state, ...next };
    if (state.at === this.state.at && state.panel === this.state.panel && state.from === this.state.from) return;
    this.state = state;
    for (const listener of this.listeners) listener();
  }

  clear(): void {
    this.set(NOTHING);
  }
}

export const CursorContext = createContext<CursorStore | null>(null);

export function useCursorStore(): CursorStore {
  const store = useContext(CursorContext);
  if (!store) throw new Error("CursorContext가 없다");
  return store;
}

export function useCursor(): CursorState {
  const store = useCursorStore();
  return useSyncExternalStore(store.subscribe, store.get, () => NOTHING);
}
