"use client";

import { ArrowUpRight } from "@phosphor-icons/react";
import { OriginalRow } from "@/features/notices/OriginalRow";
import { upcomingBenefitLabel, upcomingWhenLabel } from "@/features/notices/upcoming";
import { UpcomingWatchButton } from "@/features/notices/UpcomingWatchButton";
import { useUpcomingWatchBusy, useUpcomingWatches } from "@/features/notices/useUpcomingWatches";
import { HomeScreenGuide } from "@/features/reminders/HomeScreenGuide";
import type { PastNoticeItem, TermTask, UpcomingNoticeItem } from "@/shared/api/types";
import { MetaLine } from "@/shared/ui/MetaLine";
import { formatDotDate, formatShortDate } from "@/shared/lib/format";
import { BackToTodo, handleDetailEscape } from "./BackToTodo";
import { TaskArt } from "./TaskArt";

function resolveHistory(item: UpcomingNoticeItem): PastNoticeItem[] {
  if (item.history?.length) return item.history;
  if (item.last_posted_at) {
    return [
      {
        id: item.id,
        title: item.name,
        department: item.department,
        source_url: item.source_url,
        posted_at: item.last_posted_at,
        ends_at: item.last_ends_at,
        benefit_text: item.last_benefit_text,
      },
    ];
  }
  return [];
}

/** `UpcomingSheet.tsx`와 같은 모양과 말로 그리는 지난 공고 한 줄. */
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
        <span className="w-[5.5rem] shrink-0 text-[15px] font-bold text-fg-neutral tnum">
          {posted}
        </span>
        <span className="min-w-0 flex-1 break-keep text-[14px] text-fg-neutral-muted tnum">
          <MetaLine parts={[ends, upcomingBenefitLabel(item.benefit_text, true)]} />
        </span>
      </OriginalRow>
    </li>
  );
}

/** 알림을 켠 예정 공지 하나의 화면(`?task=coming:…`). */
export function ComingTaskView({
  task,
  item,
  onClose,
}: {
  task: TermTask;
  item: UpcomingNoticeItem;
  onClose: () => void;
}) {
  const watches = useUpcomingWatches();
  const busy = useUpcomingWatchBusy(item.id);
  const watched = watches.isWatched(item.id);
  const history = resolveHistory(item);
  const when = upcomingWhenLabel(item);

  return (
    <article
      aria-labelledby="task-title"
      onKeyDown={handleDetailEscape(onClose)}
      className="flex flex-col gap-6 pb-4"
    >
      <div className="flex flex-col gap-3">
        <BackToTodo onClick={onClose} />
        <div className="flex items-center gap-4">
          <TaskArt task={task} className="aspect-[3/4] w-[72px]" />
          <div className="min-w-0 flex-1">
            <h2
              id="task-title"
              tabIndex={-1}
              className="line-clamp-3 break-keep text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral [overflow-wrap:anywhere]"
            >
              {item.name}
            </h2>
            <p className="mt-1.5 text-[15px] text-fg-neutral-muted">
              <MetaLine parts={[{ text: when, tone: "font-bold text-fg-neutral" }, item.department]} />
            </p>
          </div>
        </div>
      </div>

      {history.length > 0 && (
        <section aria-label="지난 공고">
          <h3 className="text-[14px] font-bold text-fg-neutral-muted">지난 공고</h3>
          <ul className="mt-1 divide-y divide-stroke-neutral-muted border-b border-stroke-neutral-muted">
            {history.map((past) => (
              <PastRow key={past.id} item={past} />
            ))}
          </ul>
        </section>
      )}

      <UpcomingWatchButton
        itemName={item.name}
        watched={watched}
        busy={busy}
        variant="button"
        onToggle={() => watches.toggle(item.id)}
      />

      <HomeScreenGuide open={watches.guide} onClose={watches.closeGuide} />
    </article>
  );
}
