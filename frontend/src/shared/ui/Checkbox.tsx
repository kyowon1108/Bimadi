"use client";

import { Check } from "@phosphor-icons/react";
import { type ReactNode, useId } from "react";

/**
 * 진짜 input[type=checkbox]를 감싼 체크박스 줄.
 * 줄 전체(높이 44px 이상)를 누를 수 있고, 오른쪽에 별도 버튼(예: 보기)을 둘 수 있다.
 */
export function Checkbox({
  checked,
  onChange,
  label,
  disabled = false,
  size = "md",
  id,
  trailing,
  className = "",
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: ReactNode;
  disabled?: boolean;
  /** lg는 전체 동의처럼 강조하는 줄에 쓴다. 글자만 굵고 네모는 같아야 줄이 맞는다 */
  size?: "md" | "lg";
  id?: string;
  /** 체크와 별도로 누르는 오른쪽 동작(예: 보기). label 밖에 둔다 */
  trailing?: ReactNode;
  className?: string;
}) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const isLg = size === "lg";

  const control = (
    <label
      htmlFor={inputId}
      className={`group flex min-h-11 min-w-0 flex-1 items-center gap-3 py-2 text-start select-none ${
        disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer"
      }`}
    >
      <span className="relative inline-flex shrink-0 items-center justify-center">
        <input
          id={inputId}
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={(e) => onChange(e.target.checked)}
          className="peer sr-only"
        />
        <span
          aria-hidden
          className={`inline-flex h-[22px] w-[22px] items-center justify-center rounded-[6px] border transition-colors duration-150 ease-out peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-stroke-brand-solid motion-reduce:transition-none ${
            checked
              ? "border-brand-solid bg-brand-solid text-fg-on-brand"
              : "border-fg-neutral-subtle bg-layer-default text-transparent group-hover:border-fg-neutral"
          }`}
        >
          <Check size={14} weight="bold" />
        </span>
      </span>
      <span
        className={`min-w-0 flex-1 break-keep [overflow-wrap:anywhere] ${
          isLg
            ? "text-[16px] font-bold leading-[1.4] tracking-[-0.02em] text-fg-neutral"
            : "text-[15px] font-semibold leading-[1.45] tracking-[-0.015em] text-fg-neutral"
        }`}
      >
        {label}
      </span>
    </label>
  );

  if (!trailing) {
    return <div className={`flex items-center ${className}`}>{control}</div>;
  }

  return (
    <div className={`flex items-center gap-2 ${className}`}>
      {control}
      <div className="shrink-0">{trailing}</div>
    </div>
  );
}
