"use client";

import { Check } from "@phosphor-icons/react";
import type { CSSProperties, MouseEvent } from "react";
import type { WeekBarLayout, WeekBarSegment } from "./barLanes";
import { type CalendarAcademicItem, formatKoreanMonthDayWeekday } from "./lanes";

const isDeadline = (event: WeekBarSegment["event"]) => event.kind === "academic" && event.label.endsWith("마감");

/** 학사일정은 회색이다. 마감은 한 단계 진하게, 지난 것은 옅게 칠한다. */
function academicFill(event: WeekBarSegment["event"], today: string): CSSProperties | null {
  if (event.kind !== "academic") return null;
  const strength = event.end < today ? 7 : isDeadline(event) ? 26 : 13;
  return { backgroundColor: `color-mix(in srgb, var(--color-fg-neutral) ${strength}%, var(--color-bg-layer-basement))` };
}

interface WeekBarsProps {
  layout: WeekBarLayout;
  today: string;
  /** 데스크톱에서는 막대를 눌러 상세나 학사일정 창을 연다. 폰에서는 날짜 칸 전체가 단추라 false다. */
  interactive: boolean;
  openNoticeId?: string | null;
  openedAcademicId?: string | null;
  onOpenNotice?: (noticeId: string) => void;
  onToggleAcademic?: (event: CalendarAcademicItem, anchorEl: HTMLElement) => void;
  onSelectDay?: (day: string) => void;
}

function fillOf({ event }: WeekBarSegment, today: string): string {
  if (event.kind === "holiday") return "bg-bg-critical-weak font-medium text-fg-critical";
  if (event.kind === "academic") {
    if (event.end < today) return "font-medium text-fg-neutral-subtle";
    return isDeadline(event) ? "font-bold text-fg-neutral" : "font-medium text-fg-neutral";
  }
  return event.applied
    ? "bg-brand-weak-pressed font-medium text-fg-brand"
    : "bg-brand-solid font-semibold text-fg-on-brand";
}

const LAST_WORD = /^(.+) (시작|마감|종료)$/;

/** 두 줄짜리 하루 칸에서 앞 줄과 뒷 줄로 나눌 자리. `1차 신청`처럼 짧은 앞말은 붙인다. */
function splitTwoLines(label: string): [string, string] | null {
  const edge = LAST_WORD.exec(label);
  if (edge) return [edge[1], edge[2]];
  const words = label.split(" ").filter(Boolean);
  if (words.length < 2) return null;
  if (words.length > 2 && words[0].length + words[1].length <= 3) {
    return [`${words[0]} ${words[1]}`, words.slice(2).join(" ")];
  }
  return [words[0], words.slice(1).join(" ")];
}

/**
 * 막대 안의 이름. 폰의 하루짜리는 갤럭시 달력처럼 왼쪽부터 두 줄이고, 나머지는 한 줄이다.
 * 낱말 가운데서 줄을 바꾸지 않고, 자리가 모자라면 앞의 이름을 자르되 `시작`과 `마감`은 남긴다.
 */
function BarName({ seg }: { seg: WeekBarSegment }) {
  const { event, height } = seg;
  if (height === 1.5) {
    const two = splitTwoLines(event.label);
    if (two) {
      return (
        <span className="flex w-full min-w-0 flex-col text-left leading-[1.2]">
          <span className="flex min-w-0 items-center">
            {event.applied && <AppliedMark />}
            <span className="h-[1.2em] min-w-0 overflow-hidden break-keep [overflow-wrap:anywhere]">{two[0]}</span>
          </span>
          <span className="h-[1.2em] min-w-0 overflow-hidden break-keep [overflow-wrap:anywhere]">{two[1]}</span>
        </span>
      );
    }
    return (
      <span className="max-h-[2.4em] w-full min-w-0 overflow-hidden text-left leading-[1.2] break-keep [overflow-wrap:anywhere]">
        {event.applied && <AppliedMark />}
        {event.label}
      </span>
    );
  }
  const [, name, last] = LAST_WORD.exec(event.label) ?? ["", event.label, ""];
  return (
    <span className="flex min-w-0 items-center leading-[1.3]">
      {event.applied && <AppliedMark />}
      {/* 넘치는 글자는 아랫줄로 보내 숨긴다. 글자가 반쯤 잘리지 않고 낱말 가운데서 끊기지 않는다 */}
      <span className="h-[1.3em] min-w-0 overflow-hidden break-keep [overflow-wrap:anywhere]">{name}</span>
      {last && <span className="ml-[0.25em] shrink-0">{last}</span>}
    </span>
  );
}

function AppliedMark() {
  return <Check aria-hidden weight="bold" className="mr-0.5 inline h-[0.8em] w-[0.8em] shrink-0 align-[-0.05em]" />;
}

/** 누른 할 일의 기간. 날짜 바로 아래에 가는 선으로 긋고, 높이를 차지하지 않는다. */
export function PeriodLine({ weekDays, period }: { weekDays: string[]; period: { start: string; end: string } | null }) {
  if (!period || period.end < weekDays[0] || period.start > weekDays[6]) return null;
  const from = weekDays.findIndex((day) => day >= period.start);
  const to = weekDays.reduce((last, day, col) => (day <= period.end ? col : last), 0);
  return (
    <div aria-hidden className="pointer-events-none relative z-10 grid h-0 grid-cols-7">
      <span style={{ gridColumn: `${from + 1} / ${to + 2}` }} className="mx-1 h-[2px] -translate-y-[3px] rounded-full bg-fg-neutral" />
    </div>
  );
}

/** 한 주에 걸린 일정. 이어지는 일정은 주마다 이름을 다시 적는다. */
export function WeekBars({
  layout,
  today,
  interactive,
  openNoticeId = null,
  openedAcademicId = null,
  onOpenNotice,
  onToggleAcademic,
  onSelectDay,
}: WeekBarsProps) {
  const { weekDays, visibleSegments, visibleLaneCount, overflow, hasOverflow } = layout;
  if (visibleLaneCount === 0 && !hasOverflow) return null;

  return (
    <>
      <div
        aria-hidden={!interactive || undefined}
        className="pointer-events-none relative z-10 grid auto-rows-[0.53125rem] grid-cols-7 gap-y-[0.1875rem] md:auto-rows-[0.59375rem]"
      >
        {visibleSegments.map((seg) => {
          const { event } = seg;
          const isOpen =
            (event.kind === "saved" && openNoticeId === event.item.noticeId) ||
            (event.kind === "academic" && openedAcademicId === event.item.id);
          const isOneDay = seg.startCol === seg.endCol;
          const style: CSSProperties = {
            gridColumn: `${seg.startCol + 1} / ${seg.endCol + 2}`,
            gridRow: `${seg.lane * 2 + 1} / span ${seg.height * 2}` /* 반 줄이 한 칸이다 */,
            ...academicFill(event, today),
          };
          const look = `mx-px flex min-w-0 items-center overflow-hidden rounded-[4px] px-[2px] tracking-[-0.02em] max-[340px]:mx-0 max-[340px]:px-0 max-[340px]:tracking-[-0.08em] md:px-1 md:text-[0.75rem] ${
            isOneDay ? "text-[0.6875rem]" : "text-[0.75rem]"
          } ${
            // 한 줄에 다 안 들어가는 하루짜리는 앞부터 보인다. 가운데로 두면 양쪽이 잘린다
            isOneDay && seg.height === 1 && event.label.length > 4 ? "justify-start md:justify-center" : "justify-center"
          } ${fillOf(seg, today)} ${isOpen ? "underline underline-offset-2" : ""}`;
          const key = `${event.id}-${seg.startCol}`;

          if (!interactive || event.kind === "holiday") {
            return (
              <div key={key} aria-hidden style={style} className={look}>
                <BarName seg={seg} />
              </div>
            );
          }

          const open = (e: MouseEvent<HTMLElement>) => {
            e.stopPropagation();
            if (event.kind === "saved") onOpenNotice?.(event.item.noticeId);
            else onToggleAcademic?.(event.item, e.currentTarget);
          };
          const shared = {
            title:
              event.kind === "saved"
                ? event.item.fullTitle
                : [event.item.title, event.item.endShort].filter(Boolean).join(" "),
            "data-calendar-popover": event.kind === "academic" ? "" : undefined,
            onClick: open,
            style,
            className: `${look} pointer-events-auto cursor-pointer transition-opacity duration-150 hover:opacity-85 focus-visible:z-20`,
          };
          // 주를 넘어 이어지는 조각은 마우스로 누를 수 있되 화면 읽기에서 되풀이하지 않는다
          return seg.isFirstInMonth ? (
            <button
              key={key}
              type="button"
              aria-pressed={event.kind === "saved" ? isOpen : undefined}
              aria-expanded={event.kind === "academic" ? isOpen : undefined}
              aria-label={event.applied ? `${event.label}, 완료` : undefined}
              {...shared}
            >
              <BarName seg={seg} />
            </button>
          ) : (
            <button key={key} type="button" tabIndex={-1} aria-hidden {...shared}>
              <BarName seg={seg} />
            </button>
          );
        })}
      </div>

      {hasOverflow && (
        <div aria-hidden={!interactive || undefined} className="pointer-events-none relative z-10 grid grid-cols-7">
          {overflow.map((count, col) => {
            const day = weekDays[col];
            const look = "text-center text-[0.6875rem] leading-[1.25rem] text-fg-neutral-muted tnum md:text-[0.75rem]";
            if (count <= 0) return <span key={day} aria-hidden />;
            if (!interactive) {
              return (
                <span key={day} className={look}>
                  +{count}
                </span>
              );
            }
            return (
              <button
                key={day}
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectDay?.(day);
                }}
                aria-label={`${formatKoreanMonthDayWeekday(day)} 일정 ${count}개 더 보기`}
                className={`${look} pointer-events-auto cursor-pointer hover:text-fg-neutral`}
              >
                +{count}
              </button>
            );
          })}
        </div>
      )}
    </>
  );
}
