"use client";

import { ArrowUpRight } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import type { PastNoticeItem, UpcomingNoticeItem } from "@/shared/api/types";
import { formatDotDate, formatShortDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { Sheet } from "@/shared/ui/Sheet";
import { OriginalRow } from "./OriginalRow";
import { UpcomingWatchButton } from "./UpcomingWatchButton";
import { upcomingBenefitLabel } from "./upcoming";
import { useUpcomingWatchBusy } from "./useUpcomingWatches";

/** 지난 공고 한 줄. 이름은 창의 제목과 같으니 올라온 날, 마감, 금액만 적는다. */
function PastRow({ item }: { item: PastNoticeItem }) {
  const posted = formatDotDate(item.posted_at);
  const ends = item.ends_at ? `~${formatShortDate(item.ends_at.slice(0, 10))}` : "";
  return (
    <li>
      <OriginalRow
        href={item.source_url}
        label={`${posted} ${item.title} (새 창)`}
        className="-mx-2 flex min-h-12 items-center gap-3 rounded-[8px] px-2 py-2.5"
        linkClassName="hover:bg-layer-fill"
        icon={<ArrowUpRight size={16} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />}
      >
        <span className="w-[5.5rem] shrink-0 text-[15px] font-bold text-fg-neutral tnum">{posted}</span>
        <span className="min-w-0 flex-1 break-keep text-[14px] text-fg-neutral-muted tnum">
          <MetaLine parts={[ends, upcomingBenefitLabel(item.benefit_text, true)]} />
        </span>
      </OriginalRow>
    </li>
  );
}

export function UpcomingSheet({
  item,
  watched = false,
  onToggleWatch,
  onClose,
}: {
  item: UpcomingNoticeItem | null;
  watched?: boolean;
  onToggleWatch?: (id: string) => void;
  onClose: () => void;
}) {
  const [shown, setShown] = useState(item);
  useEffect(() => {
    if (item) setShown(item);
  }, [item]);
  const active = item ?? shown;
  const busy = useUpcomingWatchBusy(active?.id);
  const history = active?.history ?? [];
  const canWatch = active?.kind === "usual" && Boolean(onToggleWatch);

  const footer =
    canWatch && active && onToggleWatch ? (
      <UpcomingWatchButton
        itemName={active.name}
        watched={watched}
        busy={busy}
        variant="button"
        onToggle={() => onToggleWatch(active.id)}
      />
    ) : undefined;

  return (
    <Sheet open={item !== null} onClose={onClose} title={active?.name ?? ""} footer={footer}>
      {active && (
        <div className="flex flex-col gap-5">
          <p className="text-[15px] text-fg-neutral-muted">
            <MetaLine parts={[{ text: active.when, tone: "font-bold text-fg-neutral" }, active.department]} />
          </p>
          {history.length > 0 && (
            <section aria-label="지난 공고">
              <h3 className="text-[14px] font-bold text-fg-neutral-muted">지난 공고</h3>
              <ul className="mt-1 divide-y divide-stroke-neutral-muted">
                {history.map((past) => (
                  <PastRow key={past.id} item={past} />
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </Sheet>
  );
}
