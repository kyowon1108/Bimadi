"use client";

import { useCallback, useEffect, useState } from "react";

const STORAGE_KEY = "bimadi-admin-ui";
export const REFRESH = { off: 0, "10s": 10_000, "30s": 30_000, "1m": 60_000 } as const;
export type RefreshName = keyof typeof REFRESH;
export const REFRESH_LABELS: Record<RefreshName, string> = { off: "끔", "10s": "10초", "30s": "30초", "1m": "1분" };

export interface Preferences {
  refresh: RefreshName;
}

const DEFAULT: Preferences = { refresh: "30s" };

function readSaved(): Preferences {
  try {
    const saved: Partial<Preferences> = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "{}");
    return {
      refresh: saved.refresh && saved.refresh in REFRESH ? saved.refresh : DEFAULT.refresh,
    };
  } catch {
    return DEFAULT;
  }
}

/** 이 기기에 남기는 것. 토큰이나 숫자는 넣지 않는다. */
export function usePreferences() {
  const [value, setValue] = useState<Preferences>(DEFAULT);
  useEffect(() => setValue(readSaved()), []);

  const change = useCallback((part: Partial<Preferences>) => {
    setValue((prev) => {
      const next = { ...prev, ...part };
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        // 적어 두지 못해도 지금 화면에는 적용된다
      }
      return next;
    });
  }, []);
  return [value, change] as const;
}
