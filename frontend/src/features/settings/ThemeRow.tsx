"use client";

import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { readTheme, type ThemeMode, writeTheme } from "@/shared/lib/theme";
import { ListRow } from "@/shared/ui/List";

const THEME_OPTIONS: readonly { value: ThemeMode; label: string }[] = [
  { value: "system", label: "시스템" },
  { value: "light", label: "라이트" },
  { value: "dark", label: "다크" },
];

/** 화면 테마 한 줄(알약 없이 글자와 밑줄). */
export function ThemeRow() {
  const uid = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const [theme, setTheme] = useState<ThemeMode>("system");

  useEffect(() => {
    const saved = readTheme();
    if (saved !== "system") {
      setTheme(saved);
      return;
    }
    const current = document.documentElement.getAttribute("data-theme");
    if (current === "light" || current === "dark") setTheme(current);
  }, []);

  const changeTheme = (next: ThemeMode) => {
    setTheme(next);
    writeTheme(next);
    if (next === "system") {
      document.documentElement.removeAttribute("data-theme");
    } else {
      document.documentElement.setAttribute("data-theme", next);
    }
  };

  const onKeyDown = (e: KeyboardEvent, index: number) => {
    const last = THEME_OPTIONS.length - 1;
    const next = {
      ArrowRight: index === last ? 0 : index + 1,
      ArrowDown: index === last ? 0 : index + 1,
      ArrowLeft: index === 0 ? last : index - 1,
      ArrowUp: index === 0 ? last : index - 1,
      Home: 0,
      End: last,
    }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    refs.current[next]?.focus();
    changeTheme(THEME_OPTIONS[next].value);
  };

  return (
    <ListRow
      title="화면 테마"
      titleId={`${uid}-theme`}
      trailing={
        <div role="radiogroup" aria-labelledby={`${uid}-theme`} className="-mr-2 flex items-center gap-1">
          {THEME_OPTIONS.map((option, index) => {
            const on = option.value === theme;
            return (
              <button
                key={option.value}
                ref={(el) => {
                  refs.current[index] = el;
                }}
                type="button"
                role="radio"
                aria-checked={on}
                tabIndex={on ? 0 : -1}
                onClick={() => changeTheme(option.value)}
                onKeyDown={(e) => onKeyDown(e, index)}
                className={`inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-[8px] px-2 text-[13px] tracking-[-0.015em] transition-colors duration-150 hover:bg-layer-fill ${
                  on
                    ? "font-bold text-fg-neutral underline decoration-2 underline-offset-[6px]"
                    : "font-normal text-fg-neutral-subtle hover:text-fg-neutral"
                }`}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      }
    />
  );
}
