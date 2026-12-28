"use client";

import { ArrowUpRight, CaretDown } from "@phosphor-icons/react";
import { Fragment, useId, useState } from "react";
import { parseInlineText, splitPhoneTokens } from "@/features/notices/facts/detailText";
import type { TaskNoticeSection, TaskSlotLine } from "./taskPageData";

const SECTION_HEADING = "text-[14px] font-bold leading-[1.45] text-fg-neutral";
const LINE_LIST = "mt-2 flex flex-col gap-1.5 text-[15px] font-normal leading-[1.5] text-fg-neutral";

function PhoneSafeText({ text }: { text: string }) {
  const tokens = splitPhoneTokens(text);
  if (tokens.length === 1 && tokens[0].kind === "text") return <>{text}</>;
  return (
    <>
      {tokens.map((token, idx) =>
        token.kind === "phone" ? (
          <span key={idx} className="whitespace-nowrap tnum">
            {token.value}
          </span>
        ) : (
          <Fragment key={idx}>{token.value}</Fragment>
        ),
      )}
    </>
  );
}

function InlineFactText({
  text,
  programLabel = "",
}: {
  text: string;
  programLabel?: string;
}) {
  const segments = parseInlineText(text);
  return (
    <>
      {segments.map((seg, idx) =>
        seg.kind === "link" ? (
          <a
            key={idx}
            href={seg.href}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`${programLabel ? `${programLabel} ` : ""}${seg.label} (${seg.host}, 새 창)`}
            className="pressable inline py-1 text-fg-neutral underline decoration-stroke-neutral-weak underline-offset-[3px] transition-colors hover:decoration-fg-neutral"
          >
            <PhoneSafeText text={seg.label} />
            <span className="whitespace-nowrap">
              {"\u2060"}
              <ArrowUpRight
                size={13}
                weight="bold"
                aria-hidden
                className="ml-0.5 inline shrink-0 align-[-0.125em] text-fg-neutral-muted"
              />
            </span>
          </a>
        ) : (
          <PhoneSafeText key={idx} text={seg.value} />
        ),
      )}
    </>
  );
}

function SlotLineItem({ item }: { item: TaskSlotLine }) {
  return (
    <li className="min-w-0 break-keep [overflow-wrap:anywhere]">
      {item.programLabel && (
        <span className="mr-1.5 text-fg-neutral-muted">{item.programLabel}</span>
      )}
      <InlineFactText text={item.text} programLabel={item.programLabel} />
    </li>
  );
}

function PaperSection({
  section,
}: {
  section: Extract<TaskNoticeSection, { kind: "paper" }>;
}) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const shown = open ? [...section.visible, ...section.hidden] : section.visible;

  return (
    <section aria-label={section.title} className="py-5 first:pt-0 last:pb-0">
      <h3 className={SECTION_HEADING}>{section.title}</h3>
      <ul id={listId} className={LINE_LIST}>
        {shown.map((item) => (
          <SlotLineItem key={item.key} item={item} />
        ))}
      </ul>
      {section.moreCount > 0 && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen((prev) => !prev)}
          className="pressable -mb-2 mt-0.5 inline-flex min-h-11 items-center gap-1 rounded-[8px] text-[13px] font-semibold text-fg-neutral-muted hover:text-fg-neutral"
        >
          {open ? (
            <span>접기</span>
          ) : (
            <span className="tnum">외 {section.moreCount}개</span>
          )}
          <CaretDown
            size={13}
            weight="bold"
            aria-hidden
            className={`shrink-0 transition-transform duration-150 motion-reduce:transition-none ${
              open ? "rotate-180" : ""
            }`}
          />
        </button>
      )}
    </section>
  );
}

/** 공지 상세에서 읽어 온 6~9번 칸(`신청 방법`, `제출 서류`, `접수처`, `이후 일정`). 상자 없이 선으로만 나눈다. */
export function TaskNoticeSections({
  sections,
}: {
  sections: readonly TaskNoticeSection[];
}) {
  if (sections.length === 0) return null;

  return (
    <div className="divide-y divide-stroke-neutral-muted">
      {sections.map((section) => {
        if (section.kind === "method") {
          return (
            <section
              key="method"
              aria-label={section.title}
              className="py-5 first:pt-0 last:pb-0"
            >
              <h3 className={SECTION_HEADING}>{section.title}</h3>
              {section.numbered ? (
                <ol className={LINE_LIST}>
                  {section.lines.map((line, idx) => (
                    <li
                      key={`${idx}-${line}`}
                      className="flex min-w-0 items-baseline gap-2 break-keep [overflow-wrap:anywhere]"
                    >
                      <span className="shrink-0 text-fg-neutral-muted tnum">{idx + 1}.</span>
                      <span className="min-w-0 flex-1">
                        <InlineFactText text={line} />
                      </span>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="mt-2 break-keep text-[15px] font-normal leading-[1.5] text-fg-neutral [overflow-wrap:anywhere]">
                  <InlineFactText text={section.lines[0]} />
                </p>
              )}
            </section>
          );
        }

        if (section.kind === "paper") {
          return <PaperSection key="paper" section={section} />;
        }

        if (section.kind === "where") {
          return (
            <section
              key="where"
              aria-label={section.title}
              className="py-5 first:pt-0 last:pb-0"
            >
              <h3 className={SECTION_HEADING}>{section.title}</h3>
              <ul className={LINE_LIST}>
                {section.items.map((item) => (
                  <SlotLineItem key={item.key} item={item} />
                ))}
              </ul>
            </section>
          );
        }

        return (
          <section
            key="later"
            aria-label={section.title}
            className="py-5 first:pt-0 last:pb-0"
          >
            <h3 className={SECTION_HEADING}>{section.title}</h3>
            <dl className="mt-2 grid grid-cols-[fit-content(55%)_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-[15px] font-normal leading-[1.5]">
              {section.rows.map((row) => (
                <div
                  key={row.key}
                  className="col-span-2 grid grid-cols-subgrid items-baseline"
                >
                  <dt className="break-keep text-fg-neutral-muted tnum [overflow-wrap:anywhere]">
                    {row.date}
                  </dt>
                  <dd className="m-0 min-w-0 break-keep text-fg-neutral [overflow-wrap:anywhere]">
                    {row.name}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        );
      })}
    </div>
  );
}
