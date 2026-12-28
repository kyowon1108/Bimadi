import type { CSSProperties, ReactNode } from "react";

/** 글자 막대의 세 가지 폭. 화면마다 폭을 통일한다. */
export const SKELETON_W = {
  long: "w-4/5",
  mid: "w-3/5",
  short: "w-2/5",
} as const;

/** 불러오는 동안의 자리. 굵기는 글자 크기(24→h-7, 20→h-6, 16·15→h-4, 13→h-3.5)를 따른다. */
export function Skeleton({ className = "" }: { className?: string }) {
  return <span aria-hidden className={`skeleton block rounded-[6px] ${className}`} />;
}

/** 뼈대 묶음 전체(선, 점, 바탕 포함)를 0.3초 뒤에 한꺼번에 보인다. label을 주면 상태를 알린다. */
export function SkeletonGroup({
  label,
  className = "",
  style,
  children,
}: {
  label?: string;
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
}) {
  return (
    <div
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      style={style}
      className={`skeleton-group ${className}`}
    >
      {children}
    </div>
  );
}

/** 주소나 자료를 기다리는 동안 쓰는 비활성 탭 줄. TextTabs와 같은 치수를 쓴다. */
export function StaticTextTabs<T extends string>({
  tabs,
  value,
  label,
  className = "",
}: {
  tabs: readonly { id: T; label: string }[];
  value: T;
  label: string;
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={`no-scrollbar flex overflow-x-auto border-b border-stroke-neutral-muted ${className}`}
    >
      {tabs.map((tab) => {
        const on = tab.id === value;
        return (
          <span
            key={tab.id}
            className="min-h-11 shrink-0 px-2.5 first:min-w-11 first:pl-0"
          >
            <span
              className={`flex min-h-11 min-w-6 items-center justify-center whitespace-nowrap border-b-2 text-[15px] font-semibold tracking-[-0.015em] ${
                on
                  ? "border-fg-neutral text-fg-neutral"
                  : "border-transparent text-fg-neutral-subtle"
              }`}
            >
              {tab.label}
            </span>
          </span>
        );
      })}
    </div>
  );
}
