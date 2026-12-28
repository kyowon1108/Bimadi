"use client";

import { CaretDown, CaretUp, Check } from "@phosphor-icons/react";
import { useId, useRef, useState } from "react";
import type { DeadlineItem, NoticeDetail, SavedDeadline } from "@/shared/api/types";
import { deadlineStatus, dueLabel, formatDue, isUrgent } from "@/shared/lib/format";
import { hasNoticeDeadline, noticeFacts, statusIn } from "../noticeFacts";
import { foldOthersDays } from "../scheduleFold";
import { groupSchedule } from "../scheduleGroups";
import { AmountHeading } from "./DetailBookingBox";
import { deadlineKey, PRESS_MOTION } from "./detailHelpers";
import { SCHEDULE_GROUP_TITLE, scheduleGroupGap, ScheduleLineText } from "./ScheduleLines";

/** 일정 창을 여는 단추의 말. 단추는 하나이고 상태에 따라 말만 바뀐다. */
export type DetailScheduleAction = string | null;

export function isDeadlinePicked(
  deadline: DeadlineItem,
  registered: readonly SavedDeadline[],
  totalActionable: number,
): boolean {
  if (registered.some((s) => s.label === deadline.label && s.ends_at === deadline.ends_at)) {
    return true;
  }
  return (
    totalActionable === 1 &&
    registered.length === 1 &&
    registered[0].ends_at === deadline.ends_at
  );
}

/**
 * 상세 화면용 남은 날 태그. 모서리 6, 사흘 안의 마감만 빨강.
 * 바로 옆에 날짜와 시각을 적으므로 여기에는 날만 쓴다(`오늘`, `내일`, `D-5`).
 */
export function DetailDdayBadge({
  endsAt,
  isClosed,
  inPanel = false,
}: {
  endsAt: string;
  /** 공지가 닫혔으면 날이 남았어도 마감이다 */
  isClosed: boolean;
  inPanel?: boolean;
}) {
  const text = isClosed ? "마감" : dueLabel(endsAt, undefined, { time: false });
  if (!text) return null;
  const urgent = !isClosed && isUrgent(deadlineStatus(endsAt).dday, false);
  const tone = urgent
    ? "bg-critical-solid text-fg-on-brand"
    : inPanel
      ? "border border-[var(--edge-card-hover)] bg-layer-default text-fg-neutral"
      : "bg-layer-fill text-fg-neutral";
  return (
    <span
      className={`inline-flex min-h-6 max-w-full shrink-0 items-center justify-center rounded-[6px] px-2 py-0.5 text-[13px] font-bold leading-[1.2] tnum ${tone}`}
    >
      {text}
    </span>
  );
}

export function ScheduleActionButton({
  action,
  onPress,
}: {
  action: Exclude<DetailScheduleAction, null>;
  onPress: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onPress}
      className={`-my-2 -mr-2.5 inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-[8px] px-2.5 text-[14px] font-bold text-fg-brand hover:bg-layer-fill-pressed ${PRESS_MOTION}`}
    >
      {action}
    </button>
  );
}

/**
 * 마감이 여러 개일 때 읽기 전용으로 보여 주는 일정 칸.
 * 등록한 날이 있으면 같은 일에서 남의 날만 접는다. 다른 할 일은 그대로 보인다.
 */
export function DeadlineScheduleList({
  detail,
  actionableDeadlines,
  registeredDeadlines,
  scheduleAction,
  onOpenPicker,
}: {
  detail: NoticeDetail;
  actionableDeadlines: DeadlineItem[];
  registeredDeadlines: readonly SavedDeadline[];
  scheduleAction: DetailScheduleAction;
  onOpenPicker: () => void;
}) {
  const headingId = useId();
  const listId = useId();
  const sectionRef = useRef<HTMLElement>(null);
  const [open, setOpen] = useState(false);

  const total = actionableDeadlines.length;
  const isPicked = (d: DeadlineItem) => isDeadlinePicked(d, registeredDeadlines, total);
  const groups = groupSchedule(
    actionableDeadlines,
    (d) => d,
    (d) => statusIn(detail, d.ends_at).isClosed,
  );
  const withoutOthers = foldOthersDays(groups, isPicked, registeredDeadlines.length);
  if (open && !withoutOthers) setOpen(false);
  const shown = open ? groups : (withoutOthers ?? groups);

  const toggle = () => {
    setOpen(!open);
    // 긴 목록을 접으면 보던 자리가 사라지므로 일정 칸으로 돌아온다
    if (open) requestAnimationFrame(() => sectionRef.current?.scrollIntoView({ block: "nearest" }));
  };

  return (
    <section ref={sectionRef} aria-labelledby={headingId} className="scroll-mt-20">
      <div className="flex min-h-7 items-center justify-between gap-2">
        <h3 id={headingId} className="text-[16px] font-bold leading-[24px] text-fg-neutral">
          일정
        </h3>
        {scheduleAction && <ScheduleActionButton action={scheduleAction} onPress={onOpenPicker} />}
      </div>
      <div id={listId}>
        {shown.map((group, idx) => (
          <div
            key={`${group.title}-${deadlineKey(group.lines[0].deadline)}`}
            className={scheduleGroupGap(idx, Boolean(group.title))}
          >
            {group.title && <h4 className={SCHEDULE_GROUP_TITLE}>{group.title}</h4>}
            <ul className="divide-y divide-stroke-neutral-muted">
              {group.lines.map((line) => {
                const picked = isPicked(line.item);
                return (
                  <li
                    key={deadlineKey(line.deadline)}
                    className={`flex items-center gap-3 py-3 ${
                      picked ? "-mx-3 my-1 rounded-[8px] bg-brand-weak px-3" : ""
                    }`}
                  >
                    <ScheduleLineText line={line} picked={picked} />
                    {line.closed && (
                      <span className="shrink-0 text-[13px] font-semibold leading-[18px] text-fg-neutral-muted">
                        마감
                      </span>
                    )}
                    {picked && (
                      <>
                        <Check
                          size={16}
                          weight="bold"
                          aria-hidden
                          className="shrink-0 text-fg-brand"
                        />
                        <span className="sr-only">등록됨</span>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      {withoutOthers && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={toggle}
          className={`mt-1 flex min-h-11 w-full items-center justify-center gap-1.5 rounded-[8px] px-3 text-[14px] font-bold text-fg-neutral-muted hover:bg-layer-fill-pressed hover:text-fg-neutral ${PRESS_MOTION}`}
        >
          {open ? (
            <>
              <span>접기</span>
              <CaretUp size={15} weight="bold" aria-hidden />
            </>
          ) : (
            <>
              <span className="tnum">전체 일정 {total}개 보기</span>
              <CaretDown size={15} weight="bold" aria-hidden />
            </>
          )}
        </button>
      )}
    </section>
  );
}

/** 모바일·옆 창용 금액/마감 묶음. 마감 없는 공지에 분류만 남는 줄은 두지 않는다. */
export function InlineDecisionBlock({
  detail,
  actionableDeadlines,
  selectedDeadline,
  registeredDeadlines,
  scheduleAction,
  onOpenPicker,
  className = "",
}: {
  detail: NoticeDetail;
  actionableDeadlines: DeadlineItem[];
  selectedDeadline: DeadlineItem | null;
  registeredDeadlines: readonly SavedDeadline[];
  scheduleAction: DetailScheduleAction;
  onOpenPicker: () => void;
  className?: string;
}) {
  const hasAmount = Boolean(noticeFacts(detail).amount);
  const hasDeadline = hasNoticeDeadline(detail) && Boolean(selectedDeadline);
  const selectedStatus =
    hasDeadline && selectedDeadline ? statusIn(detail, selectedDeadline.ends_at) : null;
  const isMulti = actionableDeadlines.length >= 2;

  if (!hasAmount && !selectedStatus && !isMulti) return null;

  const singlePicked =
    !isMulti && selectedDeadline
      ? isDeadlinePicked(selectedDeadline, registeredDeadlines, actionableDeadlines.length)
      : false;

  return (
    <div className={`flex flex-col gap-3 ${className}`}>
      {hasAmount && (
        <div className="flex flex-wrap items-center gap-2">
          <AmountHeading detail={detail} />
        </div>
      )}
      {hasDeadline && selectedDeadline && selectedStatus && !isMulti && (
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                {singlePicked && (
                  <Check
                    size={18}
                    weight="bold"
                    aria-label="등록됨"
                    className="shrink-0 text-fg-brand"
                  />
                )}
                <p
                  className={`font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral tnum ${
                    hasAmount ? "text-[18px]" : "text-[24px]"
                  }`}
                >
                  {formatDue(selectedDeadline.starts_at, selectedDeadline.ends_at, {
                    showStartTime: true,
                    event: !selectedDeadline.is_actionable,
                  })}
                </p>
                <DetailDdayBadge
                  endsAt={selectedDeadline.ends_at}
                  isClosed={selectedStatus.isClosed}
                />
              </div>
            {scheduleAction && (
              <ScheduleActionButton action={scheduleAction} onPress={onOpenPicker} />
            )}
          </div>
        </div>
      )}
      {isMulti && (
        <DeadlineScheduleList
          detail={detail}
          actionableDeadlines={actionableDeadlines}
          registeredDeadlines={registeredDeadlines}
          scheduleAction={scheduleAction}
          onOpenPicker={onOpenPicker}
        />
      )}
    </div>
  );
}
