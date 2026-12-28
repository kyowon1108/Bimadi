"use client";

import { ArrowSquareOut } from "@phosphor-icons/react";
import { useMemo } from "react";
import type { RichSegment } from "@/shared/api/types";
import { SectionHead } from "@/shared/ui/SectionHead";
import { segmentsText, splitKeyValue } from "../answerRich";
import { tokenizeInlineUrls } from "../inlineUrls";
import { KlasMenuShots } from "../KlasMenuShots";
import type { KlasMenu } from "../klasMenus";
import { parseMethodBlocks, splitHowToEntries } from "../methodBlocks";
import { RichInline } from "./RichText";
import { BODY_PROSE, SECTION_DIVIDER } from "./styles";

const INLINE_AFTER_MAX_CHARS = 14;

/**
 * 메뉴 경로(`KLAS 로그인 → 대학생활 → ...`)를 알약 없이 화살표로 이은 글자로 보여 준다.
 */
function MethodTrail({
  before,
  nodes,
  after,
  pathLabel,
  fullText,
}: {
  before: RichSegment[];
  nodes: RichSegment[][];
  after: RichSegment[];
  pathLabel?: string;
  fullText: string;
}) {
  const beforeTrimmed = segmentsText(before).trim();
  const afterTrimmed = segmentsText(after).trim();
  const showAfter = Boolean(afterTrimmed && afterTrimmed !== ".");
  const inlineAfter = showAfter && Array.from(afterTrimmed).length <= INLINE_AFTER_MAX_CHARS;

  const renderTrailList = (ariaHidden?: boolean) => (
    <ol
      aria-hidden={ariaHidden}
      className="flex flex-wrap items-baseline gap-x-1.5 gap-y-1 text-[15px] leading-[1.55]"
    >
      {nodes.map((node, idx) => {
        const isLast = idx === nodes.length - 1;
        return (
          <li key={idx} className="inline-flex max-w-full items-baseline gap-1.5">
            {idx > 0 && (
              <span aria-hidden className="shrink-0 text-fg-neutral-subtle">
                →
              </span>
            )}
            <span className="min-w-0 break-keep font-semibold text-fg-neutral [overflow-wrap:anywhere]">
              <RichInline segments={node} linkUrls boldClassName="font-bold text-fg-neutral tnum" />
            </span>
            {!ariaHidden && isLast && inlineAfter && (
              <span className="whitespace-nowrap font-normal text-fg-neutral-muted">
                <RichInline segments={after} linkUrls />
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );

  if (pathLabel) {
    return (
      <div className="flex flex-col gap-1">
        <span className="sr-only">{fullText}</span>
        <span
          aria-hidden
          className="break-keep text-[15px] font-semibold leading-[1.45] text-fg-neutral-muted"
        >
          {pathLabel}
        </span>
        {renderTrailList(true)}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1.5">
      {beforeTrimmed && (
        <p className={BODY_PROSE}>
          <RichInline segments={before} linkUrls />
        </p>
      )}
      {renderTrailList()}
      {showAfter && !inlineAfter && (
        <p className={BODY_PROSE}>
          <RichInline segments={after} linkUrls />
        </p>
      )}
    </div>
  );
}

function MethodValue({ segments }: { segments: RichSegment[] }) {
  const blocks = parseMethodBlocks(segments);

  return (
    <div className="flex flex-col gap-2">
      {blocks.map((block, idx) => {
        if (block.kind === "trail") {
          return (
            <MethodTrail
              key={idx}
              before={block.before}
              nodes={block.nodes}
              after={block.after}
              pathLabel={block.pathLabel}
              fullText={block.fullText}
            />
          );
        }
        if (block.kind === "steps") {
          return (
            <ol key={idx} className="flex flex-col gap-2">
              {block.steps.map((step, stepIdx) => (
                <li key={stepIdx} className={`flex items-baseline gap-2 ${BODY_PROSE}`}>
                  <span
                    aria-hidden
                    className="shrink-0 text-[15px] font-semibold text-fg-neutral-subtle tnum"
                  >
                    {stepIdx + 1}.
                  </span>
                  <span className="min-w-0 flex-1">
                    <RichInline segments={step} linkUrls />
                  </span>
                </li>
              ))}
            </ol>
          );
        }
        return (
          <p key={idx} className={BODY_PROSE}>
            <RichInline segments={block.segments} linkUrls />
          </p>
        );
      })}
    </div>
  );
}

interface MethodLinkItem {
  label: string;
  host: string;
  href: string;
}

function asSingleLinkEntry(segments: RichSegment[]): MethodLinkItem | null {
  const kv = splitKeyValue(segments);
  if (!kv) return null;
  const urlParts = tokenizeInlineUrls(kv.value);
  if (urlParts.length === 1 && urlParts[0].kind === "link") {
    return { label: kv.labelText, host: urlParts[0].host, href: urlParts[0].href };
  }
  return null;
}

function MethodEntry({ segments }: { segments: RichSegment[] }) {
  const kv = splitKeyValue(segments);
  if (kv) {
    return (
      <div className="flex flex-col gap-1">
        <span className="break-keep text-[15px] font-semibold leading-[1.45] text-fg-neutral">
          <RichInline segments={kv.label} boldClassName="font-bold text-fg-neutral tnum" />
        </span>
        <MethodValue segments={kv.value} />
      </div>
    );
  }

  return <MethodValue segments={segments} />;
}

/** 절차(`방법`): 화살표로 이은 경로, 번호 단계, 링크 단추, KLAS 메뉴 그림. */
export function HowToSection({
  lines,
  headingId,
  menus,
}: {
  lines: RichSegment[][];
  headingId: string;
  menus: KlasMenu[];
}) {
  const grouped = useMemo(() => {
    const entries = splitHowToEntries(lines);
    const out: ({ kind: "links"; items: MethodLinkItem[] } | { kind: "entry"; segments: RichSegment[] })[] = [];
    for (const segs of entries) {
      const link = asSingleLinkEntry(segs);
      if (link) {
        const last = out[out.length - 1];
        if (last && last.kind === "links") {
          last.items.push(link);
        } else {
          out.push({ kind: "links", items: [link] });
        }
      } else {
        out.push({ kind: "entry", segments: segs });
      }
    }
    return out;
  }, [lines]);

  if (grouped.length === 0) return null;

  return (
    <section aria-labelledby={headingId} className={`flex flex-col gap-3 ${SECTION_DIVIDER}`}>
      <SectionHead id={headingId} title="방법" />
      <div className={grouped.length > 1 ? "flex flex-col gap-3" : undefined}>
        {grouped.map((item, idx) =>
          item.kind === "links" ? (
            <div key={idx} className="flex flex-wrap items-center gap-2">
              {item.items.map((link, linkIdx) => (
                <a
                  key={`${link.href}-${linkIdx}`}
                  href={link.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`${link.label} (${link.host}, 새 창)`}
                  className="pressable inline-flex min-h-11 max-w-full flex-wrap items-center gap-x-1.5 gap-y-0.5 rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-3 py-2 text-start transition-colors duration-150 hover:bg-layer-fill active:bg-layer-fill-pressed"
                >
                  <span className="break-keep text-[15px] font-semibold leading-[1.4] text-fg-neutral">
                    {link.label}
                  </span>
                  <span className="inline-flex items-center gap-1 text-[13px] font-normal leading-[1.4] text-fg-neutral-subtle">
                    <span>{link.host}</span>
                    <ArrowSquareOut size={14} weight="bold" aria-hidden className="shrink-0" />
                  </span>
                </a>
              ))}
            </div>
          ) : (
            <MethodEntry key={idx} segments={item.segments} />
          ),
        )}
      </div>
      <KlasMenuShots menus={menus} />
    </section>
  );
}
