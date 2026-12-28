"use client";

import { Phone } from "@phosphor-icons/react";
import { useId } from "react";
import { AskCopyBox } from "@/features/guide/OfficeCall";
import type { QuestionOffice } from "@/shared/api/types";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import { SectionHead } from "@/shared/ui/SectionHead";
import { sanitizeTel } from "../questionLinks";

/** 자료가 서로 다를 때 결론 대신 앞세우는 담당 부서 전화 단추. */
export function ConflictCallButton({ office }: { office: QuestionOffice }) {
  const name = office.name?.trim() ?? "";
  const phone = office.phone?.trim() ?? "";
  const tel = sanitizeTel(office.tel || "");

  if (tel) {
    return (
      <a
        href={`tel:${tel}`}
        aria-label={`${name ? `${name} ` : ""}전화하기 ${phone || tel}`}
        className={`${BUTTON_PRIMARY} pressable h-auto min-h-12 w-full flex-wrap justify-center px-4 py-2 text-center !font-bold md:w-auto md:self-start`}
      >
        <Phone size={18} weight="fill" aria-hidden className="shrink-0" />
        {name && <span>{name}</span>}
        <span className="tnum">{phone || tel}</span>
      </a>
    );
  }

  if (name) {
    return <p className="text-[15px] font-semibold leading-[1.4] text-fg-neutral-muted">{name}</p>;
  }

  return null;
}

/** 담당 부서 문의처. SectionHead와 한 줄로 놓는다. */
export function OfficeSection({
  office,
  checkedLabel,
  ask,
}: {
  office: QuestionOffice;
  checkedLabel: string;
  ask?: string | null;
}) {
  const headingId = useId();
  const name = office?.name?.trim() ?? "";
  const phone = office?.phone?.trim() ?? "";
  const tel = sanitizeTel(office?.tel || "");
  const hasOffice = Boolean(name || tel);
  const trimmedAsk = ask?.trim() ?? "";

  if (!hasOffice && !trimmedAsk) return null;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="문의처" />
      {hasOffice && (
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 py-3.5">
          {name && (
            <span className="min-w-0 flex-1 break-keep text-[15px] font-semibold leading-[1.4] text-fg-neutral [overflow-wrap:anywhere]">
              {name}
            </span>
          )}
          {tel && (
            <a
              href={`tel:${tel}`}
              aria-label={`${name ? `${name} ` : ""}전화하기 ${phone || tel}`}
              className="pressable inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-3.5 text-[15px] font-semibold leading-[1.35] text-fg-neutral transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed"
            >
              <Phone size={16} weight="fill" aria-hidden className="shrink-0 text-fg-neutral-muted" />
              <span className="tnum">{phone || tel}</span>
            </a>
          )}
        </div>
      )}
      <AskCopyBox ask={trimmedAsk} className={hasOffice ? "mt-1" : "mt-2"} />
      {checkedLabel && (
        <p className={`${trimmedAsk ? "mt-2 " : ""}text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-subtle tnum`}>
          {checkedLabel}
        </p>
      )}
    </section>
  );
}
