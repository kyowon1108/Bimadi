"use client";

import { useEffect, useRef } from "react";

export interface TextTab<T extends string> {
  id: T;
  label: string;
}

/** 글자만 있는 고르기 줄. 고른 것에 밑줄. 분류처럼 하나만 고르는 곳에 쓴다. */
export function TextTabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
  className = "",
}: {
  tabs: readonly TextTab<T>[];
  value: T;
  onChange: (id: T) => void;
  label: string;
  className?: string;
}) {
  const row = useRef<HTMLDivElement>(null);

  // 고른 것이 줄 밖에 있으면 보이는 자리로 옮긴다. 화면은 움직이지 않는다.
  useEffect(() => {
    const box = row.current;
    const chosen = box?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!box || !chosen) return;
    const left = chosen.offsetLeft - box.offsetLeft;
    const hidden = left < box.scrollLeft || left + chosen.offsetWidth > box.scrollLeft + box.clientWidth;
    if (hidden) box.scrollLeft = left - (box.clientWidth - chosen.offsetWidth) / 2;
  }, [value]);

  return (
    <div
      ref={row}
      role="group"
      aria-label={label}
      className={`no-scrollbar flex overflow-x-auto border-b border-stroke-neutral-muted ${className}`}
    >
      {tabs.map((tab) => {
        const on = tab.id === value;
        return (
          <button
            key={tab.id}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(tab.id)}
            className="group/tab min-h-11 shrink-0 px-2.5 first:min-w-11 first:pl-0"
          >
            <span
              className={`flex min-h-11 min-w-6 items-center justify-center whitespace-nowrap border-b-2 text-[15px] font-semibold tracking-[-0.015em] transition-colors ${
                on
                  ? "border-fg-neutral text-fg-neutral"
                  : "border-transparent text-fg-neutral-subtle group-hover/tab:text-fg-neutral"
              }`}
            >
              {tab.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
