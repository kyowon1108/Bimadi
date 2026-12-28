"use client";

import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import { nudgeSavedCount } from "@/features/saved/savedCount";
import { api, type StoredRecord } from "@/shared/api/client";
import {
  buildTargetSnapshot,
  type SaveNoticeVars,
} from "./saveCache";
import {
  enqueueSlotOp,
  finishSlotOp,
  forgetPendingSaves,
  getCurrentBookmarkRecord,
  getCurrentBookmarked,
  getStore,
} from "./saveQueue";
import { ensureStudent, hasAgreedInCache, sendSave } from "./saveTransport";

export { forgetPendingSaves, getCurrentBookmarkRecord, getCurrentBookmarked, hasAgreedInCache };

/** 찜과 같은 길로 이 기기의 손님을 만든다. 동시에 불러도 하나만 생긴다. */
export function ensureStudentNow(qc: QueryClient, onAgreed?: () => void) {
  const store = getStore(qc);
  return ensureStudent(qc, () => store.epoch, onAgreed);
}

/** 다중 마감 공지의 상세를 미리 받아 마감 선택 시트가 빈 칸 없이 바로 열리게 한다. */
export function prefetchNoticeDetail(qc: QueryClient, noticeId: string) {
  void qc.prefetchQuery({
    queryKey: ["notice", noticeId],
    queryFn: () => api.getNoticeDetail(noticeId),
  });
}

/** 찜하기. 캐시를 먼저 고쳐 즉시 반응하고, 같은 공지 요청은 순서대로 보낸다. */
export function useSaveNotice() {
  const qc = useQueryClient();
  const store = getStore(qc);

  return useMutation({
    // 끊긴 채로 찜한 척 기다리지 않고 바로 실패를 알린다
    networkMode: "always",
    onMutate: (vars: SaveNoticeVars) =>
      enqueueSlotOp(qc, store, vars.noticeId, vars.notice, (slot) =>
        buildTargetSnapshot(qc, vars, slot.desired.bookmarkRecord ?? slot.confirmed.bookmarkRecord),
      ),
    mutationFn: async (vars: SaveNoticeVars): Promise<StoredRecord | null> => {
      const slot = store.slots.get(vars.noticeId);
      const ticket = slot?.tickets.shift();
      if (!slot || !ticket) return null; // 누른 직후 내 정보를 지웠다
      const isCurrent = () => store.epoch === ticket.epoch;

      await ticket.prevTail;
      let failure: unknown;
      let before: StoredRecord | null = null;
      try {
        before = await sendSave(qc, vars, () => store.epoch, isCurrent);
      } catch (err) {
        failure = err;
      }
      ticket.releaseTurn();
      if (!isCurrent()) return null;

      const wasSaved = slot.confirmed.bookmarked;
      finishSlotOp(qc, store, vars.noticeId, slot, ticket, ticket.target, failure);
      if (failure === undefined && wasSaved === Boolean(vars.remove)) nudgeSavedCount(vars.remove ? -1 : 1);
      return before;
    },
  });
}
