"use client";

import type { UpcomingNoticeItem } from "@/shared/api/types";
import { MascotArt } from "@/shared/ui/MascotArt";
import { MetaLine } from "@/shared/ui/MetaLine";
import type { Still } from "./sources";
import { UpcomingWatchButton } from "./UpcomingWatchButton";
import { upcomingRowEvidenceLabel, upcomingWhenLabel } from "./upcoming";
import { useUpcomingWatchBusy } from "./useUpcomingWatches";

/** 스켈레톤도 같은 크기를 쓴다. */
export const UPCOMING_THUMB = "size-14 shrink-0 rounded-[8px]";

/** 예정 공지 한 줄. 작은 그림, 이름, 근거. 시기는 묶음 제목에 없을 때만 적는다. */
export function UpcomingRow({
  item,
  still,
  showWhen = false,
  watched = false,
  onSelect,
  onToggleWatch,
}: {
  item: UpcomingNoticeItem;
  still: Still;
  showWhen?: boolean;
  watched?: boolean;
  onSelect: (item: UpcomingNoticeItem) => void;
  onToggleWatch: (id: string) => void;
}) {
  const busy = useUpcomingWatchBusy(item.id);
  const meta = [showWhen && upcomingWhenLabel(item), upcomingRowEvidenceLabel(item), item.department];
  return (
    <div className="flex min-w-0 items-center">
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => onSelect(item)}
        className="group flex min-h-[72px] min-w-0 flex-1 items-center gap-3 rounded-[8px] py-2 text-start"
      >
        <span
          className={`cover relative block overflow-hidden ${UPCOMING_THUMB}`}
          style={{ backgroundColor: still.backdrop }}
        >
          <MascotArt src={still.src} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="line-clamp-2 block break-keep text-[15px] font-semibold leading-[1.35] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere] group-hover:underline">
            {item.name}
          </span>
          <span className="mt-0.5 block break-keep text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted [overflow-wrap:anywhere] tnum">
            <MetaLine parts={meta} />
          </span>
        </span>
      </button>
      <div className="-mr-2.5 shrink-0">
        <UpcomingWatchButton
          itemName={item.name}
          watched={watched}
          busy={busy}
          onToggle={() => onToggleWatch(item.id)}
        />
      </div>
    </div>
  );
}
