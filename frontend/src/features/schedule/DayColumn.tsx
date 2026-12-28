"use client";

import { BackToTodo, handleDetailEscape } from "@/features/term/BackToTodo";
import type { BookmarkRecord } from "@/shared/api/types";
import type { AcademicItem } from "./agendaData";
import { DayList } from "./DaySheet";
import { formatDaySheetTitle } from "./lanes";

/** 데스크톱에서 달력의 날을 누르면 오른쪽 칸이 그날의 일정으로 바뀐다. */
export function DayColumn({
  day,
  onClose,
  ...list
}: {
  day: string;
  today: string;
  saved: readonly BookmarkRecord[];
  academic: AcademicItem[];
  onClose: () => void;
  onOpenNotice?: (id: string) => void;
  onRemoveSaved: (noticeId: string) => void;
}) {
  return (
    <section
      aria-labelledby="day-title"
      onKeyDown={handleDetailEscape(onClose)}
      className="flex flex-col gap-3 pb-4"
    >
      <BackToTodo onClick={onClose} />
      <h2
        id="day-title"
        className="text-[20px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral tnum"
      >
        {formatDaySheetTitle(day)}
      </h2>
      <DayList day={day} {...list} />
    </section>
  );
}
