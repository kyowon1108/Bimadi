"use client";

import { useId, useMemo, useState } from "react";
import type { DeadlineItem } from "@/shared/api/types";
import { deadlineStatus, formatDue } from "@/shared/lib/format";
import { FoldToggle } from "./facts/FactLines";
import { factsCardSurface } from "./facts/FactRows";
import { plainName } from "./noticeFacts";

const VISIBLE_COUNT = 5;

function sortKey(item: DeadlineItem): string {
  const base = item.starts_at || item.ends_at;
  return base.length === 10 ? `${base}T23:59` : base;
}

/** 신청 마감이 아닌 날짜(발표, 면접, OT)를 날짜 순서대로. */
export function otherDates(deadlines: readonly DeadlineItem[]): DeadlineItem[] {
  return deadlines
    .filter((d) => !d.is_actionable && Boolean(d.ends_at))
    .sort((a, b) => sortKey(a).localeCompare(sortKey(b)) || a.ends_at.localeCompare(b.ends_at));
}

export function DateRows({ items, id }: { items: readonly DeadlineItem[]; id?: string }) {
  return (
    <ul
      id={id}
      className="m-0 grid list-none grid-cols-[fit-content(60%)_minmax(0,1fr)] gap-x-3 gap-y-1.5 p-0 text-[14px] font-medium leading-[1.55]"
    >
      {items.map((item, idx) => (
        <li
          key={`${item.label}-${item.ends_at}-${idx}`}
          className={`col-span-2 grid grid-cols-subgrid items-baseline ${
            deadlineStatus(item.ends_at).isClosed ? "opacity-50" : ""
          }`}
        >
          <span className="break-keep text-fg-neutral-muted tnum [overflow-wrap:anywhere]">
            {formatDue(item.starts_at, item.ends_at, { event: true, showStartTime: true })}
          </span>
          <span className="min-w-0 break-keep text-fg-neutral [overflow-wrap:anywhere]">
            {plainName(item.label || item.kind_label).replace(/~/g, "–")}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** 신청을 받지 않는 공지의 날짜 상자. 신청을 받는 공지의 나머지 날짜는 `자세히` 안에 있다. */
export function NoticeTimeline({
  deadlines,
  inDrawer = false,
}: {
  deadlines: DeadlineItem[];
  inDrawer?: boolean;
}) {
  const items = useMemo(() => otherDates(deadlines), [deadlines]);
  const [open, setOpen] = useState(false);
  const listId = useId();
  if (items.length === 0 || deadlines.some((d) => d.is_actionable)) return null;

  // 하나만 남으면 접지 않는다. 단추가 그 줄보다 크다
  const canFold = items.length > VISIBLE_COUNT + 1;
  const ahead = items.filter((item) => !deadlineStatus(item.ends_at).isClosed);
  const first = (ahead.length > 0 ? ahead : items).slice(0, VISIBLE_COUNT);

  return (
    <section aria-label="일정" className={factsCardSurface(inDrawer)}>
      <h3 className="mb-2 text-[14px] font-bold leading-[20px] text-fg-neutral">일정</h3>
      <DateRows id={listId} items={canFold && !open ? first : items} />
      {canFold && (
        <div className="mt-2">
          <FoldToggle
            open={open}
            rest={items.length - first.length}
            listId={listId}
            onToggle={() => setOpen((prev) => !prev)}
          />
        </div>
      )}
    </section>
  );
}
