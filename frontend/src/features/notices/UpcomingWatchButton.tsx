"use client";

import { Bell } from "@phosphor-icons/react";

/** 예정 공지(usual)의 알림 받기 종 단추. 줄(icon)과 시트(button)에서 함께 쓴다. */
export function UpcomingWatchButton({
  itemName,
  watched,
  busy = false,
  variant = "icon",
  onToggle,
}: {
  itemName: string;
  watched: boolean;
  busy?: boolean;
  variant?: "icon" | "button";
  onToggle: () => void;
}) {
  const handleClick = () => {
    if (!busy) onToggle();
  };

  if (variant === "button") {
    const tone = watched
      ? busy
        ? "scale-[0.98] border border-stroke-brand-weak bg-brand-weak-pressed text-fg-brand opacity-80 motion-reduce:scale-100"
        : "border border-stroke-brand-weak bg-brand-weak text-fg-brand hover:bg-brand-weak-pressed"
      : busy
        ? "scale-[0.98] bg-brand-solid-pressed text-fg-on-brand opacity-80 motion-reduce:scale-100"
        : "bg-brand-solid text-fg-on-brand hover:bg-brand-solid-pressed";
    return (
      <button
        type="button"
        aria-pressed={watched}
        aria-busy={busy || undefined}
        onClick={handleClick}
        className={`pressable inline-flex min-h-12 w-full items-center justify-center gap-1.5 rounded-[8px] px-4 py-2.5 text-[16px] font-bold leading-[1.35] transition-[background-color,color,transform,opacity] ${tone}`}
      >
        <Bell size={18} weight={watched ? "fill" : "bold"} aria-hidden className="shrink-0" />
        <span>{watched ? "알림 켜짐" : "알림 받기"}</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      aria-pressed={watched}
      aria-busy={busy || undefined}
      aria-label={watched ? `${itemName} 알림 끄기` : `${itemName} 알림 받기`}
      title={watched ? "알림 켜짐" : "알림 받기"}
      onClick={handleClick}
      className="group/watch inline-flex h-11 w-11 shrink-0 items-center justify-center [-webkit-tap-highlight-color:transparent]"
    >
      <span
        className={`inline-flex h-9 w-9 items-center justify-center rounded-full transition-[background-color,color,transform,opacity] duration-150 ease-out group-hover/watch:bg-layer-fill group-active/watch:scale-95 motion-reduce:transition-none motion-reduce:group-active/watch:scale-100 ${
          watched ? "text-fg-brand" : "text-fg-neutral-muted"
        } ${busy ? "scale-95 bg-layer-fill-pressed opacity-75 motion-reduce:scale-100" : ""}`}
      >
        <Bell size={20} weight={watched ? "fill" : "regular"} aria-hidden />
      </span>
    </button>
  );
}
