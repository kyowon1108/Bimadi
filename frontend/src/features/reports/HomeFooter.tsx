"use client";

import Link from "next/link";
import { useState } from "react";
import { PAGE_X } from "@/shared/ui/page";
import { ReportSheet } from "./ReportSheet";

const LINK =
  "pressable inline-flex min-h-11 items-center rounded-[8px] px-2 hover:text-fg-neutral";

export function HomeFooter() {
  const [open, setOpen] = useState(false);
  return (
    // 1024px부터는 왼쪽 메뉴 아래에 같은 것이 있다
    <footer className={`mt-12 lg:hidden ${PAGE_X} text-[13px] leading-[1.45] text-fg-neutral-subtle`}>
      <div className="flex flex-wrap items-center justify-center gap-x-1 gap-y-1 border-t border-stroke-neutral-muted pt-6">
        <Link href="/terms/" className={`${LINK} font-normal`}>
          이용약관
        </Link>
        <Link href="/privacy/" className={`${LINK} font-bold text-fg-neutral`}>
          개인정보 처리방침
        </Link>
        <button
          type="button"
          aria-haspopup="dialog"
          onClick={() => setOpen(true)}
          className={`${LINK} font-normal`}
        >
          의견 보내기
        </button>
      </div>
      <ReportSheet open={open} onClose={() => setOpen(false)} />
    </footer>
  );
}
