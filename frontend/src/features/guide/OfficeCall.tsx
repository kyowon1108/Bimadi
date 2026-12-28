"use client";

import { Phone } from "@phosphor-icons/react";
import { useId } from "react";
import { sanitizeTel } from "@/features/questions/questionLinks";
import { SectionHead } from "@/shared/ui/SectionHead";
import { useToast } from "@/shared/ui/Toast";
import type { QuestionOffice } from "./types";

export interface GuideContact {
  name: string;
  phone: string;
}

interface CallRow {
  name: string;
  phone: string;
  tel: string;
  subtitle?: string;
}

/** 전화하거나 메일을 보낼 때 그대로 복사해 쓰는 문의 문구 상자. 서버로 아무것도 보내지 않는다. */
export function AskCopyBox({
  ask,
  className = "",
}: {
  ask?: string | null;
  className?: string;
}) {
  const toast = useToast();
  const text = ask?.trim() ?? "";
  if (!text) return null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      toast("문의 내용을 복사했어요");
    } catch {
      toast("복사하지 못했어요", { failed: true });
    }
  };

  return (
    <div className={`rounded-[8px] bg-layer-fill p-4 ${className}`.trim()}>
      <p className="select-text whitespace-pre-line break-keep text-[15px] leading-[1.6] text-fg-neutral [overflow-wrap:anywhere]">
        {text}
      </p>
      <div className="mt-3 flex justify-end">
        <button
          type="button"
          onClick={copy}
          className="pressable inline-flex min-h-11 items-center justify-center rounded-[8px] border border-stroke-neutral-weak bg-layer-fill-pressed px-3.5 py-2 text-[15px] font-semibold leading-[1.35] text-fg-neutral transition-colors duration-150 hover:border-fg-neutral-subtle"
        >
          문의 내용 복사
        </button>
      </div>
    </div>
  );
}

/** 담당 부서와 추가 전화번호 목록. 누르면 바로 전화가 걸린다. */
export function OfficeCall({
  office,
  contacts,
  title = "문의처",
  subtitle,
  ask,
}: {
  office: QuestionOffice | null | undefined;
  contacts?: readonly GuideContact[];
  title?: string;
  subtitle?: string;
  ask?: string | null;
}) {
  const headingId = useId();
  const rows: CallRow[] = [];
  const seenTels = new Set<string>();

  const officeName = office?.name?.trim() ?? "";
  const officePhone = office?.phone?.trim() ?? "";
  const officeTel = sanitizeTel(office?.tel || officePhone);
  if (officeName || officeTel) {
    rows.push({ name: officeName, phone: officePhone, tel: officeTel, subtitle });
    if (officeTel) seenTels.add(`${officeName}|${officeTel}`);
  }

  for (const contact of contacts ?? []) {
    const name = contact.name?.trim() ?? "";
    const phone = contact.phone?.trim() ?? "";
    const tel = sanitizeTel(phone);
    if (!name && !tel) continue;
    const key = `${name}|${tel}`;
    if (tel && seenTels.has(key)) continue;
    if (tel) seenTels.add(key);
    rows.push({ name, phone, tel });
  }

  const trimmedAsk = ask?.trim() ?? "";
  if (rows.length === 0 && !trimmedAsk) return null;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title={title} />
      {rows.length > 0 && (
        <div className="divide-y divide-stroke-neutral-muted">
          {rows.map((row, idx) => (
            <div
              key={`${row.name}-${row.tel}-${idx}`}
              className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 py-2.5"
            >
              <div className="min-w-0 flex-1">
                {row.name && (
                  <p className="break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                    {row.name}
                  </p>
                )}
                {row.subtitle && (
                  <p className="mt-0.5 break-keep text-[13px] leading-[1.45] text-fg-neutral-muted [overflow-wrap:anywhere]">
                    {row.subtitle}
                  </p>
                )}
              </div>
              {row.tel && (
                <a
                  href={`tel:${row.tel}`}
                  aria-label={`${row.name ? `${row.name} ` : ""}전화하기 ${row.phone || row.tel}`}
                  className="pressable inline-flex min-h-11 max-w-full shrink-0 items-center justify-center gap-1.5 rounded-[8px] bg-layer-fill px-3.5 py-2 text-[15px] font-semibold leading-[1.35] text-fg-neutral transition-colors duration-150 hover:bg-layer-fill-pressed"
                >
                  <Phone size={16} weight="fill" aria-hidden className="shrink-0 text-fg-neutral-muted" />
                  <span className="tnum">{row.phone || row.tel}</span>
                </a>
              )}
            </div>
          ))}
        </div>
      )}
      <AskCopyBox ask={trimmedAsk} className="mt-2" />
    </section>
  );
}
