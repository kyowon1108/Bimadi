"use client";

import { useCallback } from "react";
import { useRemoveSaved } from "@/features/notices/useRemoveSaved";
import type { BookmarkRecord } from "@/shared/api/types";

/** 찜 화면의 찜 취소. 화면이 아는 기록은 서버의 답을 잃었을 때만 쓴다. */
export function useUndoRemoveBookmark(onRestoring?: (noticeId: string) => void) {
  const removeSaved = useRemoveSaved(onRestoring);
  return useCallback((item: BookmarkRecord) => removeSaved({ ...item.notice, id: item.notice_id }, item), [removeSaved]);
}
