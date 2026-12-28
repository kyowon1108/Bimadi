import type { ReactNode } from "react";

/** 빈 화면과 오류 화면. 그림 없이 제목 한 줄과 단추만 둔다. */
export function StateMessage({
  kind,
  title,
  action,
  className = "",
}: {
  kind: "empty" | "error";
  title: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      role={kind === "error" ? "alert" : undefined}
      className={`flex flex-col items-center px-6 py-12 text-center ${className}`}
    >
      <h2 className="text-[20px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral">
        {title}
      </h2>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export const STATE_BUTTON =
  "inline-flex h-11 items-center rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-4 text-[16px] font-semibold text-fg-neutral hover:bg-layer-fill";
