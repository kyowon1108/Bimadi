"use client";

/** 바로 켜고 끄는 단추. 누르는 곳은 높이 44, 보이는 크기는 52×32. */
export function Switch({
  on,
  busy = false,
  disabled = false,
  labelledBy,
  onChange,
}: {
  on: boolean;
  busy?: boolean;
  disabled?: boolean;
  labelledBy: string;
  onChange: (next: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-labelledby={labelledBy}
      aria-busy={busy || undefined}
      disabled={disabled}
      onClick={() => {
        if (!busy) onChange(!on);
      }}
      className="-my-1.5 inline-flex min-h-11 shrink-0 items-center rounded-full disabled:opacity-50"
    >
      <span
        className={`flex h-8 w-[52px] items-center rounded-full p-[3px] transition-colors duration-150 motion-reduce:transition-none ${
          on ? "bg-brand-solid" : "bg-fg-neutral-subtle"
        } ${busy ? "opacity-60" : ""}`}
      >
        <span
          className={`h-[26px] w-[26px] rounded-full bg-fg-on-brand shadow-[var(--shadow-card)] transition-transform duration-150 ease-out motion-reduce:transition-none ${
            on ? "translate-x-5" : ""
          }`}
        />
      </span>
    </button>
  );
}
