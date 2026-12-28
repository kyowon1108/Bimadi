"use client";

import { CalendarPlus, CaretRight } from "@phosphor-icons/react";
import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { guideHref } from "@/features/guide/guideLinks";
import { formatSpan } from "@/shared/lib/format";
import { ListRow, ListSection } from "@/shared/ui/List";
import { Sheet } from "@/shared/ui/Sheet";
import { type CalendarAcademicItem, parseIsoDate, toIsoDate } from "./lanes";

const POPOVER_WIDTH = 280;
const EDGE_MARGIN = 12;
const ANCHOR_GAP = 8;

const PRESS_MOTION =
  "transition-[background-color,transform] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100";

function nextDayIso(iso: string): string {
  const { year, monthIndex, day } = parseIsoDate(iso);
  return toIsoDate(year, monthIndex, day + 1);
}

function buildAcademicGoogleUrl(event: CalendarAcademicItem): string {
  const startStamp = event.start.slice(0, 10).replace(/-/g, "");
  const endExclusive = nextDayIso(event.end >= event.start ? event.end : event.start).replace(/-/g, "");
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: event.title,
    dates: `${startStamp}/${endExclusive}`,
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function escapeIcsText(raw: string): string {
  return raw.replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/,/g, "\\,").replace(/;/g, "\\;");
}

function downloadAcademicIcs(event: CalendarAcademicItem) {
  const startStamp = event.start.slice(0, 10).replace(/-/g, "");
  const endExclusive = nextDayIso(event.end >= event.start ? event.end : event.start).replace(/-/g, "");
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  const uid = `${startStamp}-${encodeURIComponent(event.title).slice(0, 32)}@bimadi`;
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//bimadi//academic//KO",
    "BEGIN:VEVENT",
    `UID:${uid}`,
    `DTSTAMP:${stamp}`,
    `DTSTART;VALUE=DATE:${startStamp}`,
    `DTEND;VALUE=DATE:${endExclusive}`,
    `SUMMARY:${escapeIcsText(event.title)}`,
    "END:VEVENT",
    "END:VCALENDAR",
  ];
  const blob = new Blob([`${lines.join("\r\n")}\r\n`], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${event.title.replace(/[/\\:*?"<>|]/g, " ").trim() || "schedule"}.ics`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * 학사일정 글자를 눌렀을 때 바로 옆에 뜨는 작은 창(폭 280, 모서리 12).
 * sticky 쌓임 맥락에 가려지지 않도록 document.body 포털로 띄운다.
 */
export function AcademicEventPopover({
  event,
  anchorEl,
  onClose,
}: {
  event: CalendarAcademicItem;
  anchorEl: HTMLElement;
  onClose: () => void;
}) {
  const popoverRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const [showPicker, setShowPicker] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; ready: boolean }>({
    top: -9999,
    left: -9999,
    ready: false,
  });

  useEffect(() => {
    setShowPicker(false);
  }, [event.id]);

  // 열릴 때(또는 다른 일정으로 바뀔 때) 한 번만 창으로 초점을 옮긴다. 자리를 잡기 전에는 숨어 있어 초점을 받지 못한다.
  useEffect(() => {
    if (pos.ready) popoverRef.current?.focus({ preventScroll: true });
  }, [event.id, anchorEl, pos.ready]);

  useLayoutEffect(() => {
    const updatePosition = () => {
      const pop = popoverRef.current;
      if (!pop) return;
      if (!anchorEl.isConnected) {
        onCloseRef.current();
        return;
      }
      const rect = anchorEl.getBoundingClientRect();
      // 기준 단추가 화면 또는 스크롤 영역 밖으로 벗어나면 팝오버를 닫는다.
      const scrollHost = anchorEl.closest<HTMLElement>("[data-agenda-scroll]");
      if (scrollHost) {
        const hostRect = scrollHost.getBoundingClientRect();
        if (rect.bottom <= hostRect.top || rect.top >= hostRect.bottom) {
          onCloseRef.current();
          return;
        }
      }
      if (rect.bottom < 0 || rect.top > window.innerHeight || rect.right < 0 || rect.left > window.innerWidth) {
        onCloseRef.current();
        return;
      }

      const popW = Math.min(POPOVER_WIDTH, window.innerWidth - EDGE_MARGIN * 2);
      const popH = pop.offsetHeight || 160;

      // 오른쪽 우선, 자리가 모자라면 왼쪽, 그래도 모자라면 아래·위로 배치하고 화면 안에 가둔다.
      let left = rect.right + ANCHOR_GAP;
      let top = rect.top - 8;

      if (left + popW > window.innerWidth - EDGE_MARGIN) {
        const leftCandidate = rect.left - ANCHOR_GAP - popW;
        if (leftCandidate >= EDGE_MARGIN) {
          left = leftCandidate;
        } else {
          left = Math.max(EDGE_MARGIN, Math.min(rect.left, window.innerWidth - EDGE_MARGIN - popW));
          top = rect.bottom + ANCHOR_GAP;
        }
      }

      if (top + popH > window.innerHeight - EDGE_MARGIN) {
        const aboveTop = rect.top - ANCHOR_GAP - popH;
        top =
          aboveTop >= EDGE_MARGIN
            ? aboveTop
            : Math.max(EDGE_MARGIN, window.innerHeight - EDGE_MARGIN - popH);
      }
      top = Math.max(EDGE_MARGIN, top);

      setPos({ top, left, ready: true });
    };

    updatePosition();
    const ro =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(updatePosition) : null;
    ro?.observe(anchorEl);
    if (anchorEl.parentElement) ro?.observe(anchorEl.parentElement);
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, { passive: true, capture: true });
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, { capture: true });
    };
  }, [anchorEl, event.id, showPicker]);

  useEffect(() => {
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Node | null;
      if (!target) return;
      if (popoverRef.current?.contains(target) || anchorEl.contains(target)) return;
      onCloseRef.current();
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onCloseRef.current();
        if (anchorEl.isConnected) anchorEl.focus({ preventScroll: true });
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [anchorEl]);

  if (typeof document === "undefined") return null;

  const googleUrl = buildAcademicGoogleUrl(event);
  const periodText = formatSpan(event.start, event.end >= event.start ? event.end : event.start);

  return createPortal(
    <div
      ref={popoverRef}
      role="dialog"
      aria-label={event.title}
      tabIndex={-1}
      data-calendar-popover
      style={{ top: pos.top, left: pos.left, visibility: pos.ready ? "visible" : "hidden" }}
      className="floating-surface fixed z-50 w-[280px] max-w-[calc(100vw-24px)] rounded-[12px] border border-[var(--edge-card-hover)] p-4 text-fg-neutral outline-none"
    >
      <p className="break-keep text-[15px] font-bold leading-[1.4] tracking-[-0.02em] text-fg-neutral [overflow-wrap:anywhere]">
        {event.title}
      </p>
      <p className="mt-1 text-[13px] font-normal leading-[1.4] text-fg-neutral-muted tnum">
        {periodText}
      </p>

      <div className="mt-3">
        <div className="flex flex-wrap items-center gap-2">
          {event.guide && (
            <Link
              href={guideHref(event.guide.theme, event.guide.id)}
              onClick={() => onCloseRef.current()}
              className={`inline-flex min-h-11 max-w-full cursor-pointer items-center gap-1 rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-3 py-1.5 text-[13px] font-semibold text-fg-neutral hover:bg-layer-fill ${PRESS_MOTION}`}
            >
              <span className="min-w-0 break-keep [overflow-wrap:anywhere]">
                {event.guide.tab} 가이드
              </span>
              <CaretRight size={14} weight="bold" aria-hidden className="shrink-0 text-fg-neutral-subtle" />
            </Link>
          )}
          <button
            type="button"
            aria-expanded={showPicker}
            onClick={() => setShowPicker((v) => !v)}
            className={`inline-flex min-h-11 max-w-full cursor-pointer items-center gap-1.5 rounded-[8px] border border-stroke-neutral-weak bg-layer-default px-3 py-1.5 text-[13px] font-semibold text-fg-neutral hover:bg-layer-fill ${PRESS_MOTION}`}
          >
            <CalendarPlus size={15} weight="bold" aria-hidden className="shrink-0" />
            <span>달력에 넣기</span>
          </button>
        </div>

        {showPicker && (
          <div className="mt-2 flex flex-col border-t border-stroke-neutral-muted pt-1">
            <a
              href={googleUrl}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => onCloseRef.current()}
              className="-mx-2 flex min-h-11 items-center justify-between gap-2 rounded-[8px] px-2 text-[15px] font-normal text-fg-neutral transition-colors hover:bg-layer-fill-pressed"
            >
              <span>구글 캘린더</span>
              <CaretRight size={14} weight="bold" aria-hidden className="text-fg-neutral-subtle" />
            </a>
            <button
              type="button"
              onClick={() => {
                downloadAcademicIcs(event);
                onCloseRef.current();
              }}
              className="-mx-2 flex min-h-11 cursor-pointer items-center justify-between gap-2 rounded-[8px] px-2 text-left text-[15px] font-normal text-fg-neutral transition-colors hover:bg-layer-fill-pressed"
            >
              <span>휴대폰 달력</span>
              <CaretRight size={14} weight="bold" aria-hidden className="text-fg-neutral-subtle" />
            </button>
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}

/** 폰(768px 미만)용 학사일정 아래 시트. 기간과 달력에 넣기(구글 캘린더·휴대폰 달력)를 보여 준다. */
export function AcademicEventSheet({
  event,
  onClose,
}: {
  event: CalendarAcademicItem | null;
  onClose: () => void;
}) {
  // 닫히는 동안 내용이 비지 않게 마지막 일정을 유지한다.
  const [shown, setShown] = useState(event);
  useEffect(() => {
    if (event) setShown(event);
  }, [event]);
  const item = event ?? shown;
  const periodText = item
    ? formatSpan(item.start, item.end >= item.start ? item.end : item.start)
    : "";

  return (
    <Sheet open={event !== null} onClose={onClose} title={item?.title ?? ""}>
      {item && (
        <div className="flex flex-col gap-3">
          <p className="text-[15px] font-normal leading-[1.4] text-fg-neutral-muted tnum">
            {periodText}
          </p>
          <ListSection plain>
            {item.guide && (
              <ListRow
                title={`${item.guide.tab} 가이드`}
                href={guideHref(item.guide.theme, item.guide.id)}
                onClick={onClose}
              />
            )}
            <ListRow
              title="구글 캘린더"
              href={buildAcademicGoogleUrl(item)}
              external
              onClick={onClose}
            />
            <ListRow
              title="휴대폰 달력"
              onClick={() => {
                downloadAcademicIcs(item);
                onClose();
              }}
            />
          </ListSection>
        </div>
      )}
    </Sheet>
  );
}
