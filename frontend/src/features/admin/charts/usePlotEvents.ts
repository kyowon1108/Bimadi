"use client";

import type { KeyboardEvent, PointerEvent } from "react";
import { useCursorStore } from "./cursor";
import { useDashboard } from "./DashboardContext";

const MIN_BRUSH = 2; // 이보다 짧게 끌면 누른 것으로 본다

/** 마우스를 올리면 값을 읽고, 끌면 그 동안을 크게 본다. 손가락은 훑어 읽기만 한다. */
export function usePlotEvents(panel: string) {
  const store = useCursorStore();
  const { data, zoom } = useDashboard();
  const { points, start, step } = data.window;

  const indexOf = (event: PointerEvent<HTMLElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    return Math.min(points - 1, Math.max(0, Math.floor(((event.clientX - box.left) / box.width) * points)));
  };
  return {
    onPointerDown: (event: PointerEvent<HTMLElement>) => {
      const at = indexOf(event);
      const drags = event.pointerType === "mouse" && event.button === 0;
      if (drags) event.currentTarget.setPointerCapture(event.pointerId);
      store.set({ at, panel, from: drags ? at : null });
    },
    onPointerMove: (event: PointerEvent<HTMLElement>) => store.set({ at: indexOf(event), panel }),
    onPointerUp: () => {
      const { at, from } = store.get();
      store.set({ from: null });
      if (at === null || from === null || Math.abs(at - from) < MIN_BRUSH) return;
      zoom(start + Math.min(at, from) * step, start + (Math.max(at, from) + 1) * step);
    },
    /** 손가락은 떼도 값을 남긴다. 읽을 틈이 있어야 한다 */
    onPointerLeave: (event: PointerEvent<HTMLElement>) => {
      if (event.pointerType === "mouse" && store.get().from === null) store.clear();
    },
    onPointerCancel: () => store.set({ from: null }),
    onBlur: () => store.clear(),
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      const now = store.get().at;
      const move = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 }[event.key];
      if (move !== undefined) store.set({ at: Math.min(points - 1, Math.max(0, (now ?? points) + move)), panel });
      else if (event.key === "Escape") store.clear();
      else return;
      event.preventDefault();
    },
  };
}
