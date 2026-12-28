"use client";

import { ArrowSquareOut, BookmarkSimple, Check } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import type { DeadlineItem, NoticeDetail, SavedDeadline } from "@/shared/api/types";
import { formatDue } from "@/shared/lib/format";
import { hasNoticeDeadline, noticeFacts, splitAmountUnit, statusIn } from "../noticeFacts";
import {
  DeadlineScheduleList,
  DetailDdayBadge,
  type DetailScheduleAction,
  isDeadlinePicked,
  ScheduleActionButton,
} from "./DetailDeadlines";
import { hasSeparateApplyUrl, PRESS_MOTION } from "./detailHelpers";

const CTA_PRIMARY = `inline-flex h-12 min-w-0 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-[8px] bg-brand-solid pl-4 pr-3.5 text-[16px] font-bold text-fg-on-brand hover:bg-brand-solid-pressed ${PRESS_MOTION}`;
const SAVE_SQUARE_BASE = `inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-[8px] border disabled:opacity-50 ${PRESS_MOTION}`;
const SAVE_SQUARE_OFF =
  "border-stroke-neutral-weak bg-layer-default text-fg-neutral hover:bg-layer-fill-pressed";
const SAVE_SQUARE_ON = "border-stroke-brand-solid bg-brand-weak text-fg-brand";

export function AmountHeading({ detail }: { detail: NoticeDetail }) {
  const facts = noticeFacts(detail);
  if (!facts.amount) return null;
  const { num, unit } = splitAmountUnit(facts.amount, true);
  return (
    <p
      className={`font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral text-pretty break-keep tnum ${
        facts.amount.length > 14 ? "text-[20px]" : "text-[24px]"
      }`}
    >
      {facts.amountPrefix && (
        <span className="mr-1.5 text-[14px] font-medium tracking-[-0.01em] text-fg-neutral-muted">
          {facts.amountPrefix}
        </span>
      )}
      <span>{num}</span>
      {unit && <span className="ml-0.5 text-[16px] font-bold tracking-[-0.01em]">{unit}</span>}
    </p>
  );
}

/** 찜하기 정사각형 단추 + 신청하러 가기 / 원문 보기 주 단추 */
export function DetailActionRow({
  detail,
  saved,
  opensPicker,
  canBookmark,
  onToggleBookmark,
}: {
  detail: NoticeDetail;
  saved: boolean;
  opensPicker: boolean;
  canBookmark: boolean;
  onToggleBookmark: () => void;
}) {
  const hasApplyUrl = hasSeparateApplyUrl(detail);
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        aria-pressed={saved}
        aria-haspopup={!saved && opensPicker ? "dialog" : undefined}
        aria-label={saved ? "찜 해제" : "찜하기"}
        title={saved ? "찜함" : "찜하기"}
        disabled={!canBookmark}
        onClick={onToggleBookmark}
        className={`${SAVE_SQUARE_BASE} ${saved ? SAVE_SQUARE_ON : SAVE_SQUARE_OFF}`}
      >
        <BookmarkSimple size={22} weight={saved ? "fill" : "regular"} aria-hidden />
      </button>
      <a
        href={hasApplyUrl ? detail.apply_url : detail.source_url}
        target="_blank"
        rel="noopener noreferrer"
        className={CTA_PRIMARY}
      >
        <span>{hasApplyUrl ? "신청하러 가기" : "원문 보기"}</span>
        <ArrowSquareOut size={18} aria-hidden />
      </a>
    </div>
  );
}

/** 1024px부터 단독 상세 오른쪽에 따라오는 마감·금액·단추 상자 */
export function StickyBookingBox({
  detail,
  actionableDeadlines,
  selectedDeadline,
  registeredDeadlines,
  scheduleAction,
  saved,
  opensPicker,
  canBookmark,
  onOpenPicker,
  onToggleBookmark,
}: {
  detail: NoticeDetail;
  actionableDeadlines: DeadlineItem[];
  selectedDeadline: DeadlineItem | null;
  registeredDeadlines: readonly SavedDeadline[];
  scheduleAction: DetailScheduleAction;
  saved: boolean;
  opensPicker: boolean;
  canBookmark: boolean;
  onOpenPicker: () => void;
  onToggleBookmark: () => void;
}) {
  const hasAmount = Boolean(noticeFacts(detail).amount);
  const hasDeadline = hasNoticeDeadline(detail) && Boolean(selectedDeadline);
  const selectedStatus =
    hasDeadline && selectedDeadline ? statusIn(detail, selectedDeadline.ends_at) : null;
  const isMulti = actionableDeadlines.length >= 2;
  const hasAnyDeadline = isMulti || Boolean(selectedDeadline && selectedStatus);
  const hasBookingHeader = hasAnyDeadline || hasAmount;

  const singlePicked =
    !isMulti && selectedDeadline
      ? isDeadlinePicked(selectedDeadline, registeredDeadlines, actionableDeadlines.length)
      : false;

  // 일정이 많아 화면보다 길면 끝까지 올라간 뒤에 붙는다. 단추 줄은 늘 화면 안에 있다
  const boxRef = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const watcher = new ResizeObserver(() => setHeight(box.offsetHeight));
    watcher.observe(box);
    return () => watcher.disconnect();
  }, []);

  return (
    <div
      ref={boxRef}
      style={{ top: `min(24px, calc(100dvh - ${height + 24}px))` }}
      className="panel flex flex-col gap-4 p-5 lg:sticky"
    >
      {isMulti ? (
        <DeadlineScheduleList
          detail={detail}
          actionableDeadlines={actionableDeadlines}
          registeredDeadlines={registeredDeadlines}
          scheduleAction={scheduleAction}
          onOpenPicker={onOpenPicker}
        />
      ) : selectedDeadline && selectedStatus ? (
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <DetailDdayBadge
                endsAt={selectedDeadline.ends_at}
                isClosed={selectedStatus.isClosed}
                inPanel
              />
              {singlePicked && (
                <Check
                  size={16}
                  weight="bold"
                  aria-label="등록됨"
                  className="shrink-0 text-fg-brand"
                />
              )}
            </div>
            {scheduleAction && (
              <ScheduleActionButton action={scheduleAction} onPress={onOpenPicker} />
            )}
          </div>
            <p className="text-[20px] font-bold leading-[1.35] tracking-[-0.02em] text-fg-neutral tnum">
              {formatDue(selectedDeadline.starts_at, selectedDeadline.ends_at, {
                showStartTime: true,
                event: !selectedDeadline.is_actionable,
              })}
            </p>
        </div>
      ) : null}

      {hasAmount && (
        <div className={hasAnyDeadline ? "border-t border-stroke-neutral-muted pt-3" : undefined}>
          <AmountHeading detail={detail} />
        </div>
      )}

      <div className="sticky bottom-0 -mx-5 -mb-5 rounded-b-[12px] bg-layer-fill px-5 pb-5">
        <div className={hasBookingHeader ? "border-t border-stroke-neutral-muted pt-4" : undefined}>
          <DetailActionRow
            detail={detail}
            saved={saved}
            opensPicker={opensPicker}
            canBookmark={canBookmark}
            onToggleBookmark={onToggleBookmark}
          />
        </div>
      </div>
    </div>
  );
}
