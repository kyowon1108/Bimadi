"use client";

import type { ReactNode } from "react";

/** 입력 칸 하나. 이름은 위, 입력은 좌우 끝까지. 치수는 SEED Field. */
export function Field({
  label,
  labelId,
  children,
}: {
  label: string;
  labelId: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2">
      <span id={labelId} className="text-[15px] font-semibold leading-[1.4] text-fg-neutral">
        {label}
      </span>
      {children}
    </div>
  );
}
