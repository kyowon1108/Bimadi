"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { NotAgreed } from "@/features/terms/agreement";
import type { NoticeSummary } from "@/shared/api/types";
import { useToast } from "@/shared/ui/Toast";
import {
  closeSchedulePicker,
  getSchedulePickerSnapshot,
  openSchedulePicker,
  setPendingTermsScheduleNotice,
} from "./schedulePickerStore";
import { type SavedChoice, useRemoveSaved } from "./useRemoveSaved";
import {
  ensureStudentNow,
  getCurrentBookmarked,
  hasAgreedInCache,
  prefetchNoticeDetail,
  useSaveNotice,
} from "./useSaveNotice";

export interface BookmarkToggleOptions {
  /** 이미 알고 있는 찜 기록(상세·가이드). 되돌릴 때 쓴다. */
  knownRecord?: SavedChoice;
  /** `/saved/`처럼 목록에서 빼는 동작을 따로 맡길 때. */
  onRemove?: (noticeId: string) => void;
  /** 열린 신청 마감 여부를 상세에서 이미 계산했을 때. 없으면 `open_deadline_count > 0`으로 본다. */
  hasOpenDeadlines?: boolean;
  /** 찜하거나 뺀 뒤 초점을 맞출 때. */
  onSettled?: () => void;
}

/**
 * 책갈피 단추의 공통 동작.
 * - 채워진 책갈피: 창 없이 찜과 일정을 함께 빼고 `되돌리기`를 준다.
 * - 빈 책갈피: 약관 동의가 끝난 뒤에만 책갈피를 채워 저장하고, 남은 마감이 있으면 일정 창을 연다.
 *   첫 저장이 실패하면 일정 창을 닫고 실패를 알린다.
 */
export function useBookmarkAction() {
  const qc = useQueryClient();
  const save = useSaveNotice();
  const removeSaved = useRemoveSaved();
  const toast = useToast();

  const saveBookmarkOnly = useCallback(
    async (
      notice: NoticeSummary,
      openedPicker: boolean,
      onSettled: (() => void) | undefined,
      retry: () => void,
    ) => {
      try {
        await save.mutateAsync({ noticeId: notice.id, notice: { ...notice, bookmarked: false } });
        onSettled?.();
      } catch (error) {
        if (openedPicker) closeSchedulePicker({ noticeId: notice.id });
        if (error instanceof NotAgreed) return;
        toast("찜하지 못했어요.", {
          failed: true,
          action: {
            label: "다시 시도",
            onClick: retry,
          },
        });
      }
    },
    [save, toast],
  );

  return useCallback(
    async function toggle(notice: NoticeSummary, options: BookmarkToggleOptions = {}): Promise<void> {
      const retry = () => void toggle({ ...notice, bookmarked: false }, options);
      const currentSaved = getCurrentBookmarked(qc, notice.id, notice.bookmarked);
      if (currentSaved) {
        if (options.onRemove) {
          options.onRemove(notice.id);
        } else {
          await removeSaved({ ...notice, bookmarked: true }, options.knownRecord);
          options.onSettled?.();
        }
        return;
      }

      const shouldOpenPicker =
        options.hasOpenDeadlines ?? (!notice.is_closed && notice.open_deadline_count > 0);
      if (shouldOpenPicker) {
        prefetchNoticeDetail(qc, notice.id);
      }

      if (hasAgreedInCache(qc)) {
        if (shouldOpenPicker) {
          openSchedulePicker({ noticeId: notice.id, initial: true });
        }
        await saveBookmarkOnly(notice, shouldOpenPicker, options.onSettled, retry);
        return;
      }

      setPendingTermsScheduleNotice(shouldOpenPicker ? notice.id : null);
      let saveStarted = false;
      try {
        await ensureStudentNow(qc, () => {
          saveStarted = true;
          setPendingTermsScheduleNotice(null);
          if (shouldOpenPicker && getSchedulePickerSnapshot()?.noticeId !== notice.id) {
            openSchedulePicker({ noticeId: notice.id, initial: true });
          }
          void saveBookmarkOnly(notice, shouldOpenPicker, options.onSettled, retry);
        });
      } catch (error) {
        setPendingTermsScheduleNotice(null);
        if (saveStarted || error instanceof NotAgreed) return;
        toast("찜하지 못했어요.", {
          failed: true,
          action: {
            label: "다시 시도",
            onClick: retry,
          },
        });
      }
    },
    [qc, removeSaved, saveBookmarkOnly, toast],
  );
}
