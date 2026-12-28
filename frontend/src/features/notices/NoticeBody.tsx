"use client";

import { CaretDown, CaretUp } from "@phosphor-icons/react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { NoticeBody as NoticeBodyData } from "@/shared/api/types";
import { NoticeTableBlock } from "./body/BodyTableView";
import { LegacyNoticeBody, renderParsedLines } from "./body/BodyTextView";
import {
  hasNoticeBody,
  hasVisibleLines,
  isShortNoticeBody,
  isUsableStructuredBody,
  parseStructuredLines,
} from "./body/bodyLines";
import { resolveBodyBlocks } from "./body/bodyLinks";

export { hasNoticeBody };

const FOLD_PREVIEW_MAX_PX = 220;
const FOLD_OVERFLOW_THRESHOLD_PX = 244;

function StructuredNoticeBody({ body }: { body: NoticeBodyData }) {
  const resolvedBlocks = useMemo(() => resolveBodyBlocks(body), [body]);
  if (resolvedBlocks.length === 0) return null;

  return (
    <div className="@container flex min-w-0 w-full max-w-full flex-col gap-4 [overflow-wrap:anywhere] [word-break:keep-all]">
      {resolvedBlocks.map((block, idx) => {
        if (block.kind === "table") {
          const hasVisible = block.rows.some((row) =>
            row.some((resolved) => hasVisibleLines(resolved.text)),
          );
          if (!hasVisible) return null;
          return <NoticeTableBlock key={idx} rows={block.rows} />;
        }
        const parsed = parseStructuredLines(block.text, block.spans, resolvedBlocks.length);
        if (parsed.length === 0) return null;
        return (
          <div key={idx} className="min-w-0 max-w-[68ch]">
            {renderParsedLines(parsed)}
          </div>
        );
      })}
    </div>
  );
}

function restoreClippedFocusables(root: HTMLElement) {
  const clipped = root.querySelectorAll<HTMLElement>('[data-body-clipped="1"]');
  for (const node of clipped) {
    const prev = node.dataset.prevTabindex;
    if (prev === undefined || prev === "") node.removeAttribute("tabindex");
    else node.setAttribute("tabindex", prev);
    delete node.dataset.bodyClipped;
    delete node.dataset.prevTabindex;
  }
}

export function NoticeBody({
  body,
  bodyText,
  collapsible = false,
  alwaysExpand = false,
  expandOnXl = false,
  inDrawer = false,
}: {
  body?: NoticeBodyData | null;
  bodyText?: string;
  collapsible?: boolean;
  alwaysExpand?: boolean;
  expandOnXl?: boolean;
  inDrawer?: boolean;
}) {
  const contentId = useId();
  const clipRef = useRef<HTMLDivElement>(null);

  const useStructured = isUsableStructuredBody(body);
  const hasContent = hasNoticeBody(body, bodyText);
  const shouldNeverFold = !collapsible || alwaysExpand || isShortNoticeBody(body, bodyText);
  const bodyKey = useMemo(() => (useStructured ? JSON.stringify(body) : ""), [body, useStructured]);

  const [expanded, setExpanded] = useState(false);
  const [overflows, setOverflows] = useState(!shouldNeverFold);

  useEffect(() => {
    setExpanded(false);
    setOverflows(!shouldNeverFold);
  }, [bodyKey, bodyText, shouldNeverFold]);

  useEffect(() => {
    const el = clipRef.current;
    if (!el) return;

    const sync = () => {
      if (shouldNeverFold || expanded) {
        restoreClippedFocusables(el);
        if (shouldNeverFold) setOverflows(false);
        return;
      }

      const isXlExpanded =
        expandOnXl &&
        typeof window !== "undefined" &&
        window.matchMedia("(min-width: 1280px)").matches;

      if (isXlExpanded) {
        restoreClippedFocusables(el);
        return;
      }

      const needsFold = el.scrollHeight > FOLD_OVERFLOW_THRESHOLD_PX;
      setOverflows(needsFold);
      if (!needsFold) {
        restoreClippedFocusables(el);
        return;
      }

      const clipBottom = el.getBoundingClientRect().top + FOLD_PREVIEW_MAX_PX;
      const focusables = el.querySelectorAll<HTMLElement>(
        'a[href], button, [tabindex], [role="region"]',
      );
      for (const node of focusables) {
        const rect = node.getBoundingClientRect();
        const isHiddenBelow = rect.height === 0 || rect.bottom > clipBottom - 4;
        if (isHiddenBelow) {
          if (node.dataset.bodyClipped !== "1") {
            node.dataset.prevTabindex = node.getAttribute("tabindex") ?? "";
            node.dataset.bodyClipped = "1";
          }
          node.setAttribute("tabindex", "-1");
        } else if (node.dataset.bodyClipped === "1") {
          const prev = node.dataset.prevTabindex;
          if (prev === undefined || prev === "") node.removeAttribute("tabindex");
          else node.setAttribute("tabindex", prev);
          delete node.dataset.bodyClipped;
          delete node.dataset.prevTabindex;
        }
      }
    };

    sync();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(sync) : null;
    ro?.observe(el);
    window.addEventListener("resize", sync);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", sync);
      restoreClippedFocusables(el);
    };
  }, [bodyKey, bodyText, expandOnXl, expanded, shouldNeverFold]);

  if (!hasContent) return null;

  const content = useStructured ? (
    <StructuredNoticeBody body={body} />
  ) : typeof bodyText === "string" && bodyText ? (
    <LegacyNoticeBody text={bodyText} />
  ) : null;

  if (!content) return null;
  if (shouldNeverFold) return content;

  const isClamped = !expanded && overflows;
  const fadeClass = "from-layer-fill via-layer-fill/85 to-transparent";
  const buttonSurface =
    "border border-[var(--edge-card-hover)] bg-layer-default hover:bg-layer-fill-pressed";

  return (
    <div className="min-w-0 w-full">
      <div className="relative">
        <div
          id={contentId}
          ref={clipRef}
          className={
            isClamped
              ? `max-h-[220px] overflow-hidden ${expandOnXl ? "xl:max-h-none xl:overflow-visible" : ""}`
              : ""
          }
        >
          {content}
        </div>
        {isClamped && (
          <div
            aria-hidden
            className={`pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t ${fadeClass} ${
              expandOnXl ? "xl:hidden" : ""
            }`}
          />
        )}
      </div>
      {(overflows || expanded) && (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={contentId}
          onClick={() => setExpanded((prev) => !prev)}
          className={`pressable mt-3 flex min-h-11 w-full items-center justify-center gap-1.5 rounded-[8px] px-3 text-[14px] font-bold text-fg-neutral ${buttonSurface} ${
            expandOnXl ? "xl:hidden" : ""
          }`}
        >
          {expanded ? (
            <>
              <span>접기</span>
              <CaretUp size={15} weight="bold" aria-hidden />
            </>
          ) : (
            <>
              <span>본문 더 보기</span>
              <CaretDown size={15} weight="bold" aria-hidden />
            </>
          )}
        </button>
      )}
    </div>
  );
}
