"use client";

import { CaretRight } from "@phosphor-icons/react";
import { type ReactNode, useId, useState } from "react";

/** 접어 둔 묶음. `완료 2 ›`처럼 이름과 수만 보이고 누르면 편다. */
export function Fold({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (count === 0) return null;
  return (
    <section>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="inline-flex min-h-11 items-center gap-1 rounded-[8px] text-[15px] font-semibold tracking-[-0.015em] text-fg-neutral-muted tnum hover:text-fg-neutral"
      >
        {title} {count}
        <CaretRight
          size={14}
          weight="bold"
          aria-hidden
          className={`shrink-0 transition-transform duration-150 motion-reduce:transition-none ${open ? "rotate-90" : ""}`}
        />
      </button>
      <div id={id}>{open && children}</div>
    </section>
  );
}
