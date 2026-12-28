"use client";

import { CaretDown, CaretUp } from "@phosphor-icons/react";
import { useMemo, useState } from "react";
import type { RichSegment } from "@/shared/api/types";
import { SectionHead } from "@/shared/ui/SectionHead";
import { planConditionFold, splitKeyValue } from "../answerRich";
import { KeyValueLine, RichInline } from "./RichText";
import { BODY_PROSE, SECTION_DIVIDER } from "./styles";

/** 조건 목록. 금지·제외·불가 조건은 접지 않고, 긴 조건이 많을 때만 나머지를 접는다. */
export function ConditionsSection({
  conditions,
  headingId,
}: {
  conditions: RichSegment[][];
  headingId: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const foldPlan = useMemo(() => planConditionFold(conditions), [conditions]);

  const visibleIndices =
    foldPlan.canFold && !expanded
      ? foldPlan.visibleIndices
      : conditions.map((_, idx) => idx);
  const useDividers = visibleIndices.length >= 3;

  return (
    <section aria-labelledby={headingId} className={`flex flex-col gap-2 ${SECTION_DIVIDER}`}>
      <SectionHead id={headingId} title="조건" />
      <ul className={useDividers ? "divide-y divide-stroke-neutral-muted" : "flex flex-col gap-2.5"}>
        {visibleIndices.map((idx) => {
          const segs = conditions[idx];
          const kv = splitKeyValue(segs);
          return (
            <li
              key={idx}
              className={`flex items-start gap-2.5 ${BODY_PROSE} ${
                useDividers ? "py-3 first:pt-0 last:pb-0" : ""
              }`}
            >
              <span
                aria-hidden
                className="mt-[0.65em] h-1 w-1 shrink-0 rounded-full bg-fg-neutral-subtle"
              />
              <span className="min-w-0 flex-1">
                {kv ? (
                  <KeyValueLine
                    label={kv.label}
                    labelText={kv.labelText}
                    value={kv.value}
                    valueClassName={BODY_PROSE}
                    linkUrls
                  />
                ) : (
                  <RichInline segments={segs} linkUrls />
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {foldPlan.canFold && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((prev) => !prev)}
          className="-mx-2 inline-flex min-h-11 items-center justify-center gap-1 self-start rounded-[8px] px-2 text-[15px] font-semibold text-fg-neutral-muted transition-colors duration-150 hover:bg-layer-fill hover:text-fg-neutral active:bg-layer-fill-pressed"
        >
          {expanded ? (
            <>
              <span>접기</span>
              <CaretUp size={14} weight="bold" aria-hidden />
            </>
          ) : (
            <>
              <span className="tnum">{foldPlan.hiddenCount}개 더 보기</span>
              <CaretDown size={14} weight="bold" aria-hidden />
            </>
          )}
        </button>
      )}
    </section>
  );
}
