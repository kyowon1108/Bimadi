"use client";

import { CaretDown, CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { type MouseEvent, useId, useState } from "react";
import { GuideFigure } from "@/features/guide/GuideFigure";
import type { AnswerAnnouncement, OutdatedPart } from "@/shared/api/types";
import { formatShortDate } from "@/shared/lib/format";
import { MetaLine } from "@/shared/ui/MetaLine";
import { RichInline } from "./RichText";
import { FLAT_ROW } from "./styles";

function formatAnnouncementDate(raw: string): string {
  const trimmed = raw?.trim() ?? "";
  if (!trimmed) return "";
  const formatted = formatShortDate(trimmed);
  return formatted.includes("NaN") ? trimmed : formatted;
}

export function hasOutdatedContent(outdated: OutdatedPart | null | undefined): boolean {
  if (!outdated) return false;
  const hasFigure = Boolean(
    outdated.figure && Array.isArray(outdated.figure.rows) && outdated.figure.rows.length > 0,
  );
  const hasLines =
    Array.isArray(outdated.lines) &&
    outdated.lines.some((segs) => Array.isArray(segs) && segs.some(([text]) => text.trim()));
  return hasFigure || hasLines;
}

export function hasAnnouncementContent(
  announcement: AnswerAnnouncement | null | undefined,
): announcement is AnswerAnnouncement {
  return Boolean(announcement?.notice_id?.trim() && announcement?.title?.trim());
}

/** `newer`는 `outdated.at` 자리, `basis`는 본문 줄의 끝. */
export function announcementInsertIndex(
  announcement: AnswerAnnouncement | null | undefined,
  outdated: OutdatedPart | null | undefined,
  length: number,
): number {
  if (
    announcement?.kind === "newer" &&
    outdated &&
    typeof outdated.at === "number" &&
    Number.isFinite(outdated.at)
  ) {
    return Math.max(0, Math.min(Math.trunc(outdated.at), length));
  }
  return length;
}

/** 본문 줄 사이에 놓는 공고 한 줄과 접힌 지난 학기 날짜 줄. */
export function AnswerAnnouncementBlock({
  announcement,
  outdated,
  onOpenNotice,
}: {
  announcement?: AnswerAnnouncement | null;
  outdated?: OutdatedPart | null;
  onOpenNotice: (id: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();

  const showAnnouncement = hasAnnouncementContent(announcement);
  const outdatedLines = (Array.isArray(outdated?.lines) ? outdated.lines : []).filter(
    (segs) => Array.isArray(segs) && segs.some(([text]) => text.trim()),
  );
  const hasOutdatedFigure = Boolean(
    outdated?.figure && Array.isArray(outdated.figure.rows) && outdated.figure.rows.length > 0,
  );
  const showOutdated = hasOutdatedFigure || outdatedLines.length > 0;

  if (!showAnnouncement && !showOutdated) return null;

  const kindLabel = announcement?.kind === "newer" ? "새 공고" : "근거";
  const dateLabel = announcement ? formatAnnouncementDate(announcement.posted_at) : "";
  const term = outdated?.term?.trim() ?? "";

  const handleOpen = (e: MouseEvent<HTMLAnchorElement>) => {
    if (!announcement) return;
    if (e.defaultPrevented) return;
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (window.matchMedia("(min-width: 1280px)").matches) {
      e.preventDefault();
      onOpenNotice(announcement.notice_id);
    }
  };

  return (
    <div className="divide-y divide-stroke-neutral-muted border-y border-stroke-neutral-muted">
      {showAnnouncement && announcement && (
        <div>
          <Link
            href={`/notice/?id=${encodeURIComponent(announcement.notice_id)}`}
            onClick={handleOpen}
            className={`pressable ${FLAT_ROW}`}
          >
            <span className="min-w-0 flex-1">
              <span className="line-clamp-2 break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                {announcement.title}
              </span>
              <span className="mt-1 block text-[13px] leading-[1.4] text-fg-neutral-muted tnum">
                <MetaLine parts={[kindLabel, dateLabel]} />
              </span>
            </span>
            <CaretRight
              size={16}
              weight="bold"
              aria-hidden
              className="shrink-0 translate-x-px text-fg-neutral-subtle transition-colors duration-150 group-hover/row:text-fg-neutral"
            />
          </Link>
        </div>
      )}

      {showOutdated && outdated && (
        <div>
          <button
            type="button"
            aria-expanded={expanded}
            aria-controls={panelId}
            onClick={() => setExpanded((prev) => !prev)}
            className={`pressable ${FLAT_ROW}`}
          >
            <span className="min-w-0 flex-1">
              <span className="block break-keep text-[15px] font-medium leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
                지난 학기 날짜
              </span>
              {term && (
                <span className="mt-1 block text-[13px] leading-[1.4] text-fg-neutral-muted tnum">
                  {term}
                </span>
              )}
            </span>
            <CaretDown
              size={16}
              weight="bold"
              aria-hidden
              className={`shrink-0 text-fg-neutral-subtle transition-transform duration-200 motion-reduce:transition-none ${
                expanded ? "rotate-180" : ""
              }`}
            />
          </button>

          {expanded && (
            <div id={panelId} className="flex flex-col gap-3 pb-4 pt-1">
              {hasOutdatedFigure && (
                <div className="opacity-70">
                  <GuideFigure figure={outdated.figure} />
                </div>
              )}
              {outdatedLines.length > 0 && (
                <div className="flex flex-col gap-2">
                  {outdatedLines.map((segs, idx) => (
                    <p
                      key={idx}
                      className="break-keep text-[15px] leading-[1.55] text-fg-neutral-subtle text-pretty [overflow-wrap:anywhere]"
                    >
                      <RichInline
                        segments={segs}
                        linkUrls
                        boldClassName="font-semibold text-fg-neutral-muted tnum"
                      />
                    </p>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
