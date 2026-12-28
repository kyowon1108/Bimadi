"use client";

import { CaretDown } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { SKELETON_W, Skeleton } from "@/shared/ui/Skeleton";

export const FACTS_GRID = "grid grid-cols-[minmax(44px,max-content)_minmax(0,1fr)] gap-x-3 gap-y-3";
const ROW_GRID = "grid grid-cols-[minmax(44px,auto)_minmax(0,1fr)] items-start gap-x-3";
const SUBGRID_ROW = "col-span-2 grid grid-cols-subgrid items-start";
const LABEL_COL = "whitespace-nowrap text-[14px] font-medium leading-[1.55] text-fg-neutral-muted";
const VALUE_COL = "m-0 min-w-0 text-[14px] font-medium leading-[1.55] text-fg-neutral [overflow-wrap:anywhere]";

export function factsCardSurface(_inDrawer?: boolean): string {
  return "panel p-4";
}

/** 이름과 값 한 줄. 부모 `<dl>`의 subgrid를 따른다. */
export function StaticRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={SUBGRID_ROW}>
      <dt className={LABEL_COL}>{label}</dt>
      <dd className={VALUE_COL}>{children}</dd>
    </div>
  );
}

/** 지원하기로 한 뒤에 볼 것을 모두 접어 두는 한 줄. 상자에 접는 곳은 여기 하나다. */
export function MoreRow({
  label,
  open,
  onToggle,
}: {
  label: string;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="col-span-2 border-t border-stroke-neutral-weak pt-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group pressable -mb-2 flex min-h-11 w-full items-center justify-between gap-2 text-left text-[14px] font-medium leading-[20px] text-fg-neutral-muted hover:text-fg-neutral"
      >
        {label}
        <CaretDown
          size={16}
          aria-hidden
          className={`shrink-0 transition-transform duration-150 motion-reduce:transition-none ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>
    </div>
  );
}

/** 온 뒤와 같은 세 줄: 대상(두 줄), 주의, 자세히 */
export function NoticeFactsSkeleton({ inDrawer = false }: { inDrawer?: boolean }) {
  return (
    <div className={`flex flex-col gap-3 ${factsCardSurface(inDrawer)}`}>
      {[SKELETON_W.long, SKELETON_W.mid].map((width) => (
        <div key={width} className={`${ROW_GRID} h-[22px] items-center`}>
          <Skeleton className="h-3.5 w-8" />
          <Skeleton className={`h-4 ${width}`} />
        </div>
      ))}
      <div className="-mb-2 flex h-[49px] items-center border-t border-stroke-neutral-weak pt-1">
        <Skeleton className="h-3.5 w-12" />
      </div>
    </div>
  );
}
