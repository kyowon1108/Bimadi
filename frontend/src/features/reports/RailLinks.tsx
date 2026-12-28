"use client";

import Link from "next/link";
import { useState } from "react";
import { ReportSheet } from "./ReportSheet";

const LINK = "inline-flex min-h-11 min-w-11 items-center rounded-[6px] hover:text-fg-neutral";

/** 데스크톱 왼쪽 메뉴 맨 아래. 폰에서는 홈 맨 아래(HomeFooter)와 마이에 있다. */
export function RailLinks() {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-auto hidden flex-wrap items-center gap-x-2.5 px-3 pt-4 text-[12px] leading-[1.4] text-fg-neutral-subtle lg:flex">
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        className={`${LINK} w-full text-[13px] font-semibold text-fg-neutral-muted`}
      >
        의견 보내기
      </button>
      <Link href="/terms/" className={`${LINK} font-normal`}>
        이용약관
      </Link>
      <Link href="/privacy/" className={`${LINK} font-bold text-fg-neutral-muted`}>
        개인정보 처리방침
      </Link>
      <ReportSheet open={open} onClose={() => setOpen(false)} />
    </div>
  );
}
