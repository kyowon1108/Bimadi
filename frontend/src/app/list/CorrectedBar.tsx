"use client";

import { withDirectionParticle } from "@/features/search/searchUtils";

/** 검색어를 고쳐서 찾았을 때 결과 위에 놓는 한 줄: `'장학금' 결과` + `wkdgkrrma로 찾기`. */
export function CorrectedBar({
  corrected,
  originalQuery,
  onExact,
}: {
  corrected: string;
  originalQuery: string;
  onExact: () => void;
}) {
  const cleanCorrected = corrected.trim();
  const cleanOriginal = originalQuery.trim();
  if (!cleanCorrected || !cleanOriginal || cleanCorrected === cleanOriginal) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] leading-[1.4] tracking-[-0.015em]">
      <span className="text-fg-neutral-muted">
        <strong className="font-bold text-fg-neutral">&lsquo;{cleanCorrected}&rsquo;</strong> 결과
      </span>
      <button
        type="button"
        onClick={onExact}
        className="pressable -my-2 inline-flex min-h-11 items-center rounded-[8px] px-1 font-semibold text-fg-neutral underline decoration-stroke-neutral-weak underline-offset-4 hover:decoration-fg-neutral"
      >
        {withDirectionParticle(cleanOriginal)} 찾기
      </button>
    </div>
  );
}
