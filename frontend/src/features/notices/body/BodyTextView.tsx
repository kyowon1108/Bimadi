"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { Fragment, type ReactNode, useMemo } from "react";
import { parseNoticeBody } from "./bodyLegacy";
import { findBestColonIndex } from "./bodyTextUtils";
import type { LinkSpan, ParsedLine } from "./bodyTypes";

const INLINE_LINK_CLASS =
  "rounded-[6px] px-0.5 -mx-0.5 py-[15px] text-fg-neutral underline decoration-stroke-neutral-weak underline-offset-4 transition-colors duration-150 hover:decoration-fg-neutral";

const ITEM_INDENT_CLASS: Record<0 | 1 | 2, string> = {
  0: "",
  1: "pl-2",
  2: "pl-6",
};

function renderLinkedRange(
  text: string,
  rangeStart: number,
  rangeEnd: number,
  spans: LinkSpan[],
  keyPrefix: string,
): ReactNode {
  if (rangeStart >= rangeEnd) return null;
  const relevant = spans.filter((s) => s.start >= rangeStart && s.end <= rangeEnd);
  if (relevant.length === 0) return text.slice(rangeStart, rangeEnd);

  const nodes: ReactNode[] = [];
  let cursor = rangeStart;

  relevant.forEach((span, idx) => {
    if (span.start > cursor) {
      nodes.push(<Fragment key={`${keyPrefix}-t-${idx}`}>{text.slice(cursor, span.start)}</Fragment>);
    }
    const label = text.slice(span.start, span.end);
    nodes.push(
      <a
        key={`${keyPrefix}-a-${idx}`}
        href={span.href}
        target="_blank"
        rel="noopener noreferrer"
        className={`${INLINE_LINK_CLASS} ${span.isUrlText ? "break-all" : ""}`}
      >
        {label}
      </a>,
    );
    cursor = span.end;
  });

  if (cursor < rangeEnd) {
    nodes.push(<Fragment key={`${keyPrefix}-tail`}>{text.slice(cursor, rangeEnd)}</Fragment>);
  }
  return nodes;
}

export function renderRichText(
  text: string,
  spans: LinkSpan[],
  allowKeyValue = true,
  labelStrongClass = "font-semibold text-fg-neutral",
): ReactNode {
  const colonIdx = allowKeyValue ? findBestColonIndex(text, spans) : -1;

  if (colonIdx > 0) {
    const labelNode = renderLinkedRange(text, 0, colonIdx, spans, "k");
    const valueNode = renderLinkedRange(text, colonIdx + 1, text.length, spans, "v");
    return (
      <>
        <span className={labelStrongClass}>{labelNode}</span>
        <span className="text-fg-neutral-subtle">:</span>
        {valueNode}
      </>
    );
  }

  return renderLinkedRange(text, 0, text.length, spans, "r");
}

export function renderParsedLines(lines: ParsedLine[], compact = false): ReactNode {
  const baseGap = compact ? "gap-1" : "gap-2";
  const textSize = compact ? "text-[14px] leading-[1.55]" : "text-[16px] leading-[1.6]";

  return (
    <div className={`flex flex-col ${baseGap} ${textSize} text-fg-neutral`}>
      {lines.map((line, idx) => {
        const prevLine = idx > 0 ? lines[idx - 1] : undefined;
        if (line.kind === "heading") {
          const followsSameLevelItem =
            line.level === 1 && prevLine?.kind === "item" && prevLine.level === 1;
          const spacing = idx > 0 && !followsSameLevelItem ? "mt-2" : "";
          const weight = line.level === 0 ? "font-bold" : "font-semibold";
          return (
            <p
              key={idx}
              className={`${spacing} flex items-baseline gap-2 ${weight} text-fg-neutral text-pretty ${
                line.level === 1 ? "pl-2" : ""
              }`}
            >
              {line.marker && <span className="shrink-0 tnum">{line.marker}</span>}
              <span className="min-w-0 flex-1">{renderRichText(line.text, line.spans, false)}</span>
            </p>
          );
        }

        if (line.kind === "url") {
          return (
            <div key={idx} className="min-w-0">
              <a
                href={line.href}
                target="_blank"
                rel="noopener noreferrer"
                className="pressable inline-flex min-h-11 max-w-full items-center gap-2 rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-3 py-2 text-[14px] font-medium leading-[1.4] text-fg-neutral transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed break-all"
              >
                <span className="min-w-0">{line.text}</span>
                <ArrowSquareOut size={16} aria-hidden className="shrink-0 text-fg-neutral-subtle" />
              </a>
            </div>
          );
        }

        if (line.kind === "note") {
          return (
            <div
              key={idx}
              className={`flex items-baseline gap-2 text-[14px] leading-[1.6] text-fg-neutral-muted text-pretty ${
                line.indent ? "pl-2" : ""
              }`}
            >
              <span className="shrink-0">{line.marker}</span>
              <div className="min-w-0 flex-1">
                <span>
                  {renderRichText(line.text, line.spans, true, "font-semibold text-fg-neutral-muted")}
                </span>
                {line.continuations.map((cont, cIdx) => (
                  <span key={cIdx} className="mt-0.5 block">
                    {renderRichText(cont.text, cont.spans, true, "font-semibold text-fg-neutral-muted")}
                  </span>
                ))}
              </div>
            </div>
          );
        }

        if (line.kind === "item") {
          const markerTone = line.strongPrefix ? "font-semibold text-fg-neutral" : "text-fg-neutral-muted";
          return (
            <div key={idx} className={`flex items-baseline gap-2 text-pretty ${ITEM_INDENT_CLASS[line.level]}`}>
              <span className={`shrink-0 tnum ${markerTone}`}>{line.marker}</span>
              <div className="min-w-0 flex-1">
                <span>{renderRichText(line.text, line.spans, true)}</span>
                {line.continuations.map((cont, cIdx) => (
                  <span key={cIdx} className="mt-1 block">
                    {renderRichText(cont.text, cont.spans, true)}
                  </span>
                ))}
              </div>
            </div>
          );
        }

        return (
          <p key={idx} className="text-pretty">
            {renderRichText(line.text, line.spans, true)}
          </p>
        );
      })}
    </div>
  );
}

/** 구조화 본문이 없는 예전 공지용 일반 텍스트 렌더러. */
export function LegacyNoticeBody({ text }: { text: string }) {
  const blocks = useMemo(() => parseNoticeBody(text), [text]);
  if (blocks.length === 0) return null;

  return (
    <div className="flex max-w-[68ch] flex-col gap-3 text-[16px] leading-[1.6] text-fg-neutral [overflow-wrap:anywhere] [word-break:keep-all]">
      {blocks.map((block, idx) => {
        if (block.kind === "heading") {
          return (
            <p key={idx} className="mt-1 flex items-baseline gap-2 font-bold text-fg-neutral first:mt-0 text-pretty">
              <span className="shrink-0 tnum">{block.marker}</span>
              <span className="min-w-0 flex-1">{block.text}</span>
            </p>
          );
        }
        if (block.kind === "bullets") {
          return (
            <ul key={idx} className="flex flex-col gap-2">
              {block.items.map((item, i) => (
                <li key={i} className="flex items-baseline gap-2 text-pretty">
                  <span className="shrink-0 text-fg-neutral-muted">{item.marker}</span>
                  <span className="min-w-0 flex-1">{item.text}</span>
                </li>
              ))}
            </ul>
          );
        }
        if (block.kind === "note") {
          return (
            <p key={idx} className="flex items-baseline gap-2 text-[14px] leading-[1.6] text-fg-neutral-muted text-pretty">
              <span className="shrink-0">{block.marker}</span>
              <span className="min-w-0 flex-1">{block.text}</span>
            </p>
          );
        }
        return (
          <p key={idx} className="whitespace-pre-line text-pretty">
            {block.text}
          </p>
        );
      })}
    </div>
  );
}
