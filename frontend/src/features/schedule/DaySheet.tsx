"use client";

import { CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { memo, useEffect, useMemo, useState } from "react";
import { guideHref } from "@/features/guide/guideLinks";
import { META_STRONG, NoticeRow } from "@/features/notices/NoticeRow";
import { SaveRemoveProvider } from "@/features/notices/SaveButton";
import type { BookmarkRecord } from "@/shared/api/types";
import { formatDue, formatSpan } from "@/shared/lib/format";
import { Sheet } from "@/shared/ui/Sheet";
import {
  type AcademicItem,
  buildDayNoticeEntries,
  type DayNoticeEntry,
} from "./agendaData";
import { daySpanCount, formatAcademicTitle, formatDaySheetTitle } from "./lanes";

function normalizeName(name: string): string {
  return name.trim().replace(/\s+/g, " ");
}

const DayNoticeRow = memo(function DayNoticeRow({
  entry,
  showEndDate = false,
  onOpen,
}: {
  entry: DayNoticeEntry;
  showEndDate?: boolean;
  onOpen?: (id: string) => void;
}) {
  const details = showEndDate
    ? [formatDue(null, entry.endsAt), entry.labelText].filter(Boolean)
    : entry.note;
  const note = entry.isApplied
    ? [{ text: "완료", tone: META_STRONG }, ...details]
    : details;

  return <NoticeRow notice={entry.notice} due={false} note={note} onOpen={onOpen} />;
});

/** 그날 걸려 있는 일정 전부. 그날 끝나는 것이 맨 위다. */
export function DayList({
  day,
  today,
  saved,
  academic,
  onLeave,
  onOpenNotice,
  onRemoveSaved,
}: {
  day: string;
  today: string;
  saved: readonly BookmarkRecord[];
  academic: AcademicItem[];
  onLeave?: () => void;
  onOpenNotice?: (id: string) => void;
  onRemoveSaved?: (noticeId: string) => void;
}) {
  const dayEntries = useMemo(
    () => buildDayNoticeEntries(saved, day, today),
    [day, saved, today],
  );

  const dayAcademic = useMemo(() => {
    const byKey = new Map<string, AcademicItem>();
    for (const item of academic) {
      const end = item.end >= item.start ? item.end : item.start;
      if (item.start > day || end < day) continue;
      const key = `${normalizeName(formatAcademicTitle(item.title))}|${item.start}|${end}`;
      const existing = byKey.get(key);
      if (!existing || (!existing.guide && item.guide)) {
        byKey.set(key, { ...item, end });
      }
    }
    return Array.from(byKey.values()).sort(
      (a, b) =>
        (a.end === day ? 0 : 1) - (b.end === day ? 0 : 1) ||
        a.start.localeCompare(b.start) ||
        daySpanCount(b.start, b.end) - daySpanCount(a.start, a.end) ||
        a.title.localeCompare(b.title, "ko"),
    );
  }, [academic, day]);

  const isEmpty = dayEntries.length === 0 && dayAcademic.length === 0;

  const body = isEmpty ? (
    <p className="py-3.5 text-[13px] text-fg-neutral-subtle">일정 없음</p>
  ) : (
    <div className="divide-y divide-stroke-neutral-muted">
      {dayEntries.map((entry) => (
        <DayNoticeRow
          key={entry.entryKey}
          entry={entry}
          showEndDate={entry.endsAt.slice(0, 10) !== day}
          onOpen={onOpenNotice}
        />
      ))}
      {dayAcademic.map((item) => {
        const end = item.end >= item.start ? item.end : item.start;
        const label = formatAcademicTitle(item.title);
        const periodLabel = end > item.start ? formatSpan(item.start, end) : "";
        const key = `${item.start}-${end}-${item.title}`;

        if (item.guide) {
          return (
            <Link
              key={key}
              href={guideHref(item.guide.theme, item.guide.id)}
              onClick={onLeave}
              className="flex min-h-11 w-full items-center justify-between gap-3 py-3.5 text-left transition-colors hover:text-fg-neutral"
            >
              <span className="min-w-0 break-keep text-[15px] font-normal leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                {label}
              </span>
              <span className="flex shrink-0 items-center gap-1 text-[13px] leading-[1.45] text-fg-neutral-muted tnum">
                {periodLabel && <span>{periodLabel}</span>}
                <CaretRight size={14} weight="bold" aria-hidden className="text-fg-neutral-subtle" />
              </span>
            </Link>
          );
        }

        return (
          <div
            key={key}
            className="flex min-h-11 w-full items-baseline justify-between gap-3 py-3.5 text-left"
          >
            <span className="min-w-0 break-keep text-[15px] font-normal leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
              {label}
            </span>
            {periodLabel && (
              <span className="shrink-0 text-[13px] leading-[1.45] text-fg-neutral-muted tnum">
                {periodLabel}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );

  return onRemoveSaved ? (
    <SaveRemoveProvider onRemove={onRemoveSaved}>{body}</SaveRemoveProvider>
  ) : (
    body
  );
}

/** 폰에서 날짜를 눌렀을 때 그날의 일정을 보여 주는 아래 시트. */
export function DaySheet({
  day,
  onClose,
  ...list
}: {
  day: string | null;
  today: string;
  saved: readonly BookmarkRecord[];
  academic: AcademicItem[];
  onClose: () => void;
  onRemoveSaved?: (noticeId: string) => void;
}) {
  const [shownDay, setShownDay] = useState(day);
  useEffect(() => {
    if (day) setShownDay(day);
  }, [day]);

  const activeDay = day ?? shownDay;

  return (
    <Sheet open={day !== null} onClose={onClose} title={activeDay ? formatDaySheetTitle(activeDay) : ""}>
      {activeDay && <DayList day={activeDay} onLeave={onClose} {...list} />}
    </Sheet>
  );
}
