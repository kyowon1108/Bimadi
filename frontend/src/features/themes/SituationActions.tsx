"use client";

import {
  ArrowSquareOut,
  BookmarkSimple,
  CalendarBlank,
  FileText,
} from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { type MouseEvent, useState } from "react";
import { periodScheduleHref } from "@/features/guide/guideLinks";
import type { GuideSituation } from "@/features/guide/types";
import { PRESS_MOTION } from "@/features/notices/detail/detailHelpers";
import { findRecord, hasRegistered } from "@/features/notices/savedRecord";
import { SchedulePicker } from "@/features/notices/SchedulePicker";
import { useBookmarkAction } from "@/features/notices/useBookmarkAction";
import {
  getCurrentBookmarkRecord,
  getCurrentBookmarked,
  prefetchNoticeDetail,
} from "@/features/notices/useSaveNotice";
import { isHttpUrl } from "@/features/questions/questionLinks";
import { api } from "@/shared/api/client";
import { deadlineStatus } from "@/shared/lib/format";
import { BUTTON_PRIMARY, BUTTON_SECONDARY } from "@/shared/ui/buttons";

const BTN_FLEX = "h-auto min-h-12 w-full py-2.5 text-center leading-[1.3] break-keep";
const SAVE_SQUARE_BASE = `inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-[8px] border ${PRESS_MOTION}`;
const SAVE_SQUARE_OFF =
  "border-stroke-neutral-weak bg-layer-default text-fg-neutral hover:bg-layer-fill-pressed";
const SAVE_SQUARE_ON = "border-stroke-brand-solid bg-brand-weak text-fg-brand";

/**
 * 상황 화면의 주 단추와 보조 단추.
 * - 공지가 있으면 상세와 같이 책갈피 + `신청하러 가기`(없으면 `공지 보기`)를 두고,
 *   찜한 뒤 남은 마감이 있으면 `일정 등록`이나 `일정 수정`을 아래에 둔다.
 * - 공지가 없으면 `신청하러 가기`나 `일정에서 보기`를 둔다.
 */
export function SituationActions({
  situation,
  onOpenNotice,
  stacked = false,
}: {
  situation: GuideSituation;
  onOpenNotice: (id: string) => void;
  stacked?: boolean;
}) {
  const qc = useQueryClient();
  const toggleBookmark = useBookmarkAction();
  const [picking, setPicking] = useState(false);

  const actionUrl =
    situation.action?.url && isHttpUrl(situation.action.url)
      ? situation.action.url.trim()
      : "";
  const actionLabel = situation.action?.label?.trim() || "신청하러 가기";
  const notice = situation.notice;
  const when = situation.when;
  const hasScheduleDate = Boolean(when?.starts_on?.trim() || when?.ends_at?.trim());

  const saved = notice ? getCurrentBookmarked(qc, notice.id, notice.bookmarked) : false;

  const bookmarksQuery = useQuery({
    queryKey: ["bookmarks"],
    queryFn: api.getBookmarks,
    enabled: Boolean(notice && saved),
  });

  if (!actionUrl && !notice && !hasScheduleDate) return null;

  if (notice) {
    const queryRecord =
      findRecord(bookmarksQuery.data?.items, notice.id);
    const record = getCurrentBookmarkRecord(qc, notice.id, queryRecord);
    const isRegistered = saved && hasRegistered(record);
    const hasOpenDeadlines = !notice.is_closed && notice.open_deadline_count > 0;
    const canSave =
      saved || hasOpenDeadlines || !when || !deadlineStatus(when.ends_at).isClosed;

    const prefetch = () => {
      if (!saved && hasOpenDeadlines) {
        prefetchNoticeDetail(qc, notice.id);
      }
    };

    const handleOpenNoticeClick = (e: MouseEvent<HTMLAnchorElement>) => {
      if (e.defaultPrevented) return;
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      if (window.matchMedia("(min-width: 1280px)").matches) {
        e.preventDefault();
        onOpenNotice(notice.id);
      }
    };

    return (
      <>
        <div className="flex flex-col gap-2.5">
          <div className="flex items-center gap-2">
            {canSave && (
              <button
                type="button"
                aria-pressed={saved}
                aria-haspopup={!saved && hasOpenDeadlines ? "dialog" : undefined}
                aria-label={saved ? "찜 해제" : "찜하기"}
                title={saved ? "찜함" : "찜하기"}
                onPointerDown={prefetch}
                onMouseEnter={prefetch}
                onFocus={prefetch}
                onClick={() =>
                  void toggleBookmark(
                    { ...notice, bookmarked: saved },
                    {
                      knownRecord: record ?? undefined,
                      hasOpenDeadlines,
                    },
                  )
                }
                className={`${SAVE_SQUARE_BASE} ${saved ? SAVE_SQUARE_ON : SAVE_SQUARE_OFF}`}
              >
                <BookmarkSimple size={22} weight={saved ? "fill" : "regular"} aria-hidden />
              </button>
            )}
            {actionUrl ? (
              <a
                href={actionUrl}
                target="_blank"
                rel="noopener noreferrer"
                aria-label={`${actionLabel} (새 창)`}
                className={`${BUTTON_PRIMARY} pressable min-w-0 flex-1 whitespace-nowrap`}
              >
                <span>{actionLabel}</span>
                <ArrowSquareOut size={18} weight="bold" aria-hidden className="shrink-0" />
              </a>
            ) : (
              <Link
                href={`/notice/?id=${encodeURIComponent(notice.id)}`}
                onClick={handleOpenNoticeClick}
                className={`${BUTTON_PRIMARY} pressable min-w-0 flex-1 whitespace-nowrap`}
              >
                <FileText size={18} aria-hidden className="shrink-0" />
                <span>공지 보기</span>
              </Link>
            )}
          </div>

          {saved && record && hasOpenDeadlines && (
            <button
              type="button"
              onClick={() => setPicking(true)}
              className={`${BUTTON_SECONDARY} pressable w-full`}
            >
              {isRegistered ? "일정 수정" : "일정 등록"}
            </button>
          )}
        </div>

        <SchedulePicker
          noticeId={record?.notice_id ?? notice.id}
          open={picking}
          onClose={() => setPicking(false)}
        />
      </>
    );
  }

  const scheduleButton = hasScheduleDate ? (
    <Link
      href={periodScheduleHref(when)}
      className={`${actionUrl ? BUTTON_SECONDARY : BUTTON_PRIMARY} ${BTN_FLEX} pressable`}
    >
      <CalendarBlank size={18} aria-hidden className="shrink-0" />
      <span>일정에서 보기</span>
    </Link>
  ) : null;

  const actionButton = actionUrl ? (
    <a
      href={actionUrl}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${actionLabel} (새 창)`}
      className={`${BUTTON_PRIMARY} ${BTN_FLEX} pressable`}
    >
      <span>{actionLabel}</span>
      <ArrowSquareOut size={18} weight="bold" aria-hidden className="shrink-0" />
    </a>
  ) : null;

  const layoutClass =
    stacked || !actionButton || !scheduleButton
      ? "flex flex-col gap-2.5"
      : "grid grid-cols-1 gap-2.5 min-[360px]:grid-cols-2";

  return (
    <div className={layoutClass}>
      {actionButton}
      {scheduleButton}
    </div>
  );
}
