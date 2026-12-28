"use client";

import { useState } from "react";
import { ReportSheet } from "./ReportSheet";

/** 공지 상세 맨 아래의 틀린 내용 알리기 단추. */
export function ReportLink({ noticeId }: { noticeId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex min-h-11 items-center justify-end">
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        className="pressable -mr-2 inline-flex min-h-11 shrink-0 items-center rounded-[8px] px-2 text-[13px] font-medium leading-[1.4] text-fg-neutral-subtle underline underline-offset-4 hover:text-fg-neutral"
      >
        틀린 내용 알리기
      </button>
      <ReportSheet open={open} onClose={() => setOpen(false)} noticeId={noticeId} />
    </div>
  );
}
