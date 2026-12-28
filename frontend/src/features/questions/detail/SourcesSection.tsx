"use client";

import { ArrowSquareOut, CaretDown, CaretUp } from "@phosphor-icons/react";
import { useId, useState } from "react";
import type { QuestionSource } from "@/shared/api/types";
import { formatDotDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { SectionHead } from "@/shared/ui/SectionHead";
import { isHttpUrl } from "../questionLinks";
import { FLAT_ROW, FOLD_TOGGLE_ROW } from "./styles";

const INITIAL_SOURCE_LIMIT = 3;
const FOLD_SOURCE_MIN = 5;

/** 시행일은 규정과 법령에만 쓴다. 화면에서 직접 본 KLAS는 확인한 날, 공지는 올린 날이다. */
function sourceDate({ url, effective_date }: { url: string; effective_date: string }): string {
  const day = formatDotDate(effective_date);
  if (/^https:\/\/(?:rule\.kw\.ac\.kr|www\.law\.go\.kr)\//.test(url)) return `${day} 시행`;
  return url.includes("klas.kw.ac.kr") ? `${day} 확인` : day;
}

/** 근거 한 줄(외부 링크 또는 일반 줄). SourcesSection과 CollapsedSourcesSection이 함께 쓴다. */
function SourceRow({ source }: { source: QuestionSource }) {
  const href = typeof source.url === "string" && isHttpUrl(source.url) ? source.url.trim() : "";
  const effectiveLabel = source.effective_date?.trim() ? sourceDate(source) : "";
  const inner = (
    <>
      <span className="min-w-0 flex-1">
        <span className="block break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
          {source.title}
        </span>
        {effectiveLabel && (
          <span className="mt-1 block text-[13px] leading-[1.4] text-fg-neutral-subtle tnum">
            {effectiveLabel}
          </span>
        )}
      </span>
      {href && (
        <ArrowSquareOut
          size={16}
          aria-hidden
          className="shrink-0 text-fg-neutral-subtle transition-colors duration-150 group-hover/row:text-fg-neutral"
        />
      )}
    </>
  );

  return href ? (
    <div>
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={`${source.title} (새 창)`}
        className={FLAT_ROW}
      >
        {inner}
      </a>
    </div>
  ) : (
    <div className="flex min-h-[52px] items-center justify-between gap-3 py-3.5">{inner}</div>
  );
}

/** 근거와 출처 목록. 5개 이상이면 처음 3개만 보이고 나머지는 접는다. */
export function SourcesSection({
  sources,
  checkedLabel,
}: {
  sources: QuestionSource[];
  checkedLabel?: string;
}) {
  const headingId = useId();
  const [expanded, setExpanded] = useState(false);
  const valid = sources.filter((s) => s && typeof s.title === "string" && s.title.trim().length > 0);
  if (valid.length === 0) return null;

  const canFold = valid.length >= FOLD_SOURCE_MIN;
  const visible = canFold && !expanded ? valid.slice(0, INITIAL_SOURCE_LIMIT) : valid;
  const remaining = valid.length - INITIAL_SOURCE_LIMIT;

  return (
    <section aria-labelledby={headingId}>
      <SectionHead id={headingId} title="근거" />
      <div className="divide-y divide-stroke-neutral-muted">
        {visible.map((source, idx) => (
          <SourceRow key={`${source.title}-${idx}`} source={source} />
        ))}
        {canFold && (
          <div>
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setExpanded((prev) => !prev)}
              className={FOLD_TOGGLE_ROW}
            >
              {expanded ? (
                <>
                  <span>접기</span>
                  <CaretUp size={14} weight="bold" aria-hidden />
                </>
              ) : (
                <>
                  <span className="tnum">{remaining}개 더 보기</span>
                  <CaretDown size={14} weight="bold" aria-hidden />
                </>
              )}
            </button>
          </div>
        )}
      </div>
      {checkedLabel && (
        <p className="mt-2 text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-subtle tnum">
          {checkedLabel}
        </p>
      )}
    </section>
  );
}

/** 새 답 화면용 접힌 근거 한 줄(`근거 2개`, `12.27 확인`). 누르면 출처 목록이 펼쳐진다. */
export function CollapsedSourcesSection({
  sources,
  checkedLabel,
}: {
  sources: QuestionSource[];
  checkedLabel?: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const listId = useId();
  const valid = sources.filter((s) => s && typeof s.title === "string" && s.title.trim().length > 0);

  if (valid.length === 0) {
    if (!checkedLabel) return null;
    return (
      <p className="border-t border-stroke-neutral-muted pt-4 text-[13px] leading-[1.4] tracking-[-0.015em] text-fg-neutral-subtle tnum">
        {checkedLabel}
      </p>
    );
  }

  return (
    <section aria-label="근거" className="border-t border-stroke-neutral-muted pt-1">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={listId}
        onClick={() => setExpanded((prev) => !prev)}
        className="pressable -mx-3 flex min-h-11 w-[calc(100%+24px)] items-center justify-between gap-2 rounded-[8px] px-3 py-2.5 text-left text-[13px] font-normal leading-[1.4] tracking-[-0.015em] text-fg-neutral-muted transition-colors duration-150 hover:bg-layer-fill hover:text-fg-neutral active:bg-layer-fill-pressed focus-visible:-outline-offset-2"
      >
        <span className="min-w-0 break-keep tnum [overflow-wrap:anywhere]">
          <MetaLine parts={[`근거 ${valid.length}개`, checkedLabel]} />
        </span>
        <CaretDown
          size={16}
          weight="bold"
          aria-hidden
          className={`shrink-0 text-fg-neutral-subtle transition-transform duration-150 motion-reduce:transition-none ${
            expanded ? "rotate-180" : ""
          }`}
        />
      </button>

      {expanded && (
        <div id={listId} className="mt-1 divide-y divide-stroke-neutral-muted">
          {valid.map((source, idx) => (
            <SourceRow key={`${source.title}-${idx}`} source={source} />
          ))}
        </div>
      )}
    </section>
  );
}
