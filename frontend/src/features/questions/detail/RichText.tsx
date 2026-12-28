"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { Fragment, type ReactNode } from "react";
import type { RichSegment } from "@/shared/api/types";
import { groupRichParagraphBlocks, splitKeyValue } from "../answerRich";
import { tokenizeInlineUrls } from "../inlineUrls";
import { nowrapParts, splitNowrapTokens } from "./nowrapTokens";
import { BODY_PROSE, PROMOTED_VALUE_PROSE } from "./styles";

const SHORT_KV_LABEL_CHARS = 7;
const EMPHASIS_CLASS = "font-bold text-fg-neutral tnum";

export function renderTypographyText(text: string): ReactNode {
  const parts = splitNowrapTokens(text);
  if (parts.length === 1) return text;
  return parts.map((part, idx) => {
    if (idx % 2 !== 1) return <Fragment key={idx}>{part}</Fragment>;
    const chunks = nowrapParts(part);
    if (chunks.length === 0) return <Fragment key={idx}>{part}</Fragment>;
    if (chunks.length === 1) {
      return (
        <span key={idx} className="whitespace-nowrap">
          {chunks[0]}
        </span>
      );
    }
    return (
      <Fragment key={idx}>
        {chunks.map((chunk, chunkIdx) => (
          <Fragment key={chunkIdx}>
            {chunkIdx > 0 && <wbr />}
            <span className="whitespace-nowrap">{chunk}</span>
          </Fragment>
        ))}
      </Fragment>
    );
  });
}

/** 서버가 고른 굵은 구간만 굵게·진하게 그린다. 화면에서 따로 값을 더 고르지 않는다. */
export function RichInline({
  segments,
  linkUrls = false,
  boldClassName = EMPHASIS_CLASS,
}: {
  segments: RichSegment[];
  linkUrls?: boolean;
  boldClassName?: string;
}) {
  const renderSegs = (segs: RichSegment[], keyPrefix: string) =>
    segs.map(([text, bold], idx) =>
      bold ? (
        <strong key={`${keyPrefix}-${idx}`} className={boldClassName}>
          {renderTypographyText(text)}
        </strong>
      ) : (
        <Fragment key={`${keyPrefix}-${idx}`}>{renderTypographyText(text)}</Fragment>
      ),
    );

  if (!linkUrls) {
    return <>{renderSegs(segments, "s")}</>;
  }

  const parts = tokenizeInlineUrls(segments);
  return (
    <>
      {parts.map((part, idx) => {
        if (part.kind === "segments") {
          return <Fragment key={idx}>{renderSegs(part.segments, `p${idx}`)}</Fragment>;
        }
        return (
          <a
            key={idx}
            href={part.href}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`${part.label} (${part.host}, 새 창)`}
            className="pressable -my-[9px] inline-flex min-h-11 items-center align-baseline text-fg-neutral underline decoration-stroke-neutral-weak underline-offset-4 transition-colors duration-150 hover:decoration-fg-neutral"
          >
            <span className="inline-flex items-center gap-0.5 font-semibold">
              <span>{part.label}</span>
              <ArrowSquareOut size={14} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
            </span>
          </a>
        );
      })}
    </>
  );
}

/** `이름: 값` 한 줄. 이름이 짧으면 2열, 길면 위아래로 나눠 390px에서도 값이 좁아지지 않게 한다. */
export function KeyValueLine({
  label,
  labelText,
  value,
  valueClassName,
  labelClassName = "text-[15px] font-semibold leading-[1.5] text-fg-neutral",
  linkUrls = false,
}: {
  label: RichSegment[];
  labelText: string;
  value: RichSegment[];
  valueClassName: string;
  labelClassName?: string;
  linkUrls?: boolean;
}) {
  const shortLabel = Array.from(labelText).length <= SHORT_KV_LABEL_CHARS;

  if (shortLabel) {
    return (
      <div className="grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-3">
        <span className={`shrink-0 break-keep ${labelClassName}`}>
          <RichInline segments={label} boldClassName="font-bold text-fg-neutral tnum" />
        </span>
        <span className={`min-w-0 ${valueClassName}`}>
          <RichInline segments={value} linkUrls={linkUrls} />
        </span>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-0.5">
      <span className={`break-keep [overflow-wrap:anywhere] ${labelClassName}`}>
        <RichInline segments={label} boldClassName="font-bold text-fg-neutral tnum" />
      </span>
      <span className={valueClassName}>
        <RichInline segments={value} linkUrls={linkUrls} />
      </span>
    </div>
  );
}

function RichParagraphList({
  items,
  promoted = false,
}: {
  items: RichSegment[][];
  promoted?: boolean;
}) {
  const kvItems = items.map((segs) => splitKeyValue(segs));
  const allKv = kvItems.every(Boolean);
  const allShortKv =
    allKv &&
    kvItems.every((kv) => kv && Array.from(kv.labelText).length <= SHORT_KV_LABEL_CHARS);
  const valueClass = promoted ? PROMOTED_VALUE_PROSE : BODY_PROSE;
  const labelClass = promoted
    ? "text-[16px] font-bold leading-[1.5] text-fg-neutral"
    : "text-[15px] font-semibold leading-[1.5] text-fg-neutral";

  if (allShortKv) {
    return (
      <ul className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 divide-y divide-stroke-neutral-muted">
        {kvItems.map((kv, idx) =>
          kv ? (
            <li
              key={idx}
              className="col-span-2 grid grid-cols-subgrid items-baseline py-2 first:pt-0 last:pb-0"
            >
              <span className={`shrink-0 break-keep ${labelClass}`}>
                <RichInline segments={kv.label} boldClassName="font-bold text-fg-neutral tnum" />
              </span>
              <span className={`min-w-0 ${valueClass}`}>
                <RichInline segments={kv.value} linkUrls />
              </span>
            </li>
          ) : null,
        )}
      </ul>
    );
  }

  if (allKv) {
    return (
      <ul className="divide-y divide-stroke-neutral-muted">
        {kvItems.map((kv, idx) =>
          kv ? (
            <li key={idx} className="py-2 first:pt-0 last:pb-0">
              <KeyValueLine
                label={kv.label}
                labelText={kv.labelText}
                value={kv.value}
                valueClassName={valueClass}
                labelClassName={labelClass}
                linkUrls
              />
            </li>
          ) : null,
        )}
      </ul>
    );
  }

  return (
    <ul className="flex flex-col gap-2">
      {items.map((segs, idx) => {
        const kv = kvItems[idx];
        return (
          <li key={idx} className={`flex items-start gap-2.5 ${valueClass}`}>
            <span
              aria-hidden
              className="mt-[0.65em] h-1.5 w-1.5 shrink-0 rounded-full bg-fg-neutral-subtle"
            />
            <span className="min-w-0 flex-1">
              {kv ? (
                <KeyValueLine
                  label={kv.label}
                  labelText={kv.labelText}
                  value={kv.value}
                  valueClassName={valueClass}
                  labelClassName={labelClass}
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
  );
}

export function ParagraphBlocks({
  paragraphs,
  promoteFirstBlock = false,
}: {
  paragraphs: RichSegment[][];
  promoteFirstBlock?: boolean;
}) {
  const blocks = groupRichParagraphBlocks(paragraphs);
  return (
    <>
      {blocks.map((block, idx) => {
        const promoted = promoteFirstBlock && idx === 0;
        const textClass = promoted ? PROMOTED_VALUE_PROSE : BODY_PROSE;
        const labelClass = promoted
          ? "text-[16px] font-bold leading-[1.5] text-fg-neutral"
          : "text-[15px] font-semibold leading-[1.5] text-fg-neutral";
        if (block.kind === "list") {
          return <RichParagraphList key={idx} items={block.items} promoted={promoted} />;
        }
        const kv = splitKeyValue(block.segments);
        if (kv) {
          return (
            <div key={idx}>
              <KeyValueLine
                label={kv.label}
                labelText={kv.labelText}
                value={kv.value}
                valueClassName={textClass}
                labelClassName={labelClass}
                linkUrls
              />
            </div>
          );
        }
        return (
          <p key={idx} className={textClass}>
            <RichInline segments={block.segments} linkUrls />
          </p>
        );
      })}
    </>
  );
}

export function DiffersParagraphs({
  lines,
  className = BODY_PROSE,
}: {
  lines: RichSegment[][];
  className?: string;
}) {
  if (lines.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      {lines.map((segs, idx) => (
        <p key={idx} className={className}>
          <RichInline segments={segs} linkUrls />
        </p>
      ))}
    </div>
  );
}
