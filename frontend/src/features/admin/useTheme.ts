"use client";

import { useCallback, useEffect, useState } from "react";
import { readTheme, writeTheme } from "@/shared/lib/theme";

type Theme = "dark" | "light";
const DEVICE_DARK = "(prefers-color-scheme: dark)";

function currentTheme(): Theme {
  const chosen = readTheme();
  if (chosen !== "system") return chosen;
  return window.matchMedia(DEVICE_DARK).matches ? "dark" : "light";
}

/** 비마디의 화면 테마를 그대로 쓴다. 고르지 않았으면 기기 설정을 따른다. */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    const read = () => setTheme(currentTheme());
    read();
    const device = window.matchMedia(DEVICE_DARK);
    device.addEventListener("change", read);
    return () => device.removeEventListener("change", read);
  }, []);

  const toggle = useCallback(() => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    writeTheme(next);
    document.documentElement.setAttribute("data-theme", next);
    setTheme(next);
  }, []);
  return { theme, toggle };
}
