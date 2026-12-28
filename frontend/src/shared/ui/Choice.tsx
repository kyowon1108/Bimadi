"use client";

import { type KeyboardEvent, useRef } from "react";

const MOTION =
  "transition-[background-color,color,border-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100";

const SHAPE = {
  /** 내 정보를 넣을 때 (재학 상태, 학년, 신고 종류). 같은 폭의 칸이 좌우 끝까지 찬다. */
  box: {
    group: "grid w-full auto-cols-fr grid-flow-col gap-2",
    item: `min-h-[48px] rounded-[8px] border px-2 py-2 text-[15px] leading-[1.4] tnum ${MOTION}`,
    on: "border-fg-neutral bg-fg-neutral font-bold text-layer-default",
    off: "border-stroke-neutral-weak font-normal text-fg-neutral hover:bg-layer-fill",
  },
  /** 공지 안의 과정을 고를 때. 이름 길이대로 늘어서고 줄이 바뀐다. */
  tag: {
    group: "flex w-full flex-wrap gap-1.5",
    item: `min-h-11 max-w-full break-keep rounded-[8px] border px-3 py-1.5 text-left text-[14px] leading-[1.35] tnum ${MOTION}`,
    on: "border-fg-neutral bg-fg-neutral font-bold text-layer-default",
    off: "border-stroke-neutral-weak bg-layer-default font-medium text-fg-neutral hover:bg-layer-fill",
  },
} as const;

/** 하나만 고르는 버튼 묶음. 고른 것을 다시 누르면 clearValue로 되돌린다. */
export function Choice<T extends string | number>({
  shape,
  labelledBy,
  options,
  value,
  clearValue,
  disabled,
  onChange,
}: {
  shape: keyof typeof SHAPE;
  labelledBy: string;
  options: readonly { value: T; label: string; name?: string }[];
  value: T;
  clearValue?: T;
  disabled?: boolean;
  onChange: (value: T) => void;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const style = SHAPE[shape];
  const picked = options.findIndex((o) => o.value === value);

  const onKeyDown = (e: KeyboardEvent, index: number) => {
    const last = options.length - 1;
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
    onChange(options[next].value);
  };

  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className={style.group}>
      {options.map((option, index) => {
        const on = index === picked;
        return (
          <button
            key={option.value}
            ref={(el) => {
              refs.current[index] = el;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            aria-label={option.name}
            disabled={disabled}
            tabIndex={on || (picked < 0 && index === 0) ? 0 : -1}
            onClick={() => {
              if (!on) onChange(option.value);
              else if (clearValue !== undefined) onChange(clearValue);
            }}
            onKeyDown={(e) => onKeyDown(e, index)}
            className={`${style.item} ${on ? style.on : style.off} disabled:opacity-50`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
