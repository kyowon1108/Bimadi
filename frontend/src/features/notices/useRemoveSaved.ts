"use client";

import { NotAgreed } from "@/features/terms/agreement";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { ApiError, api, type StoredRecord } from "@/shared/api/client";
import type { BookmarkRecord, NoticeSummary, SavedDeadline } from "@/shared/api/types";
import { useToast } from "@/shared/ui/Toast";
import type { ChosenDeadline } from "./saveCache";
import { findRecord, isRecordOf } from "./savedRecord";
import { watchNotice } from "./saveQueue";
import { useSaveNotice } from "./useSaveNotice";

/** 되돌릴 때 필요한 것: 등록한 마감과 그것을 끝낸 때. */
export type SavedChoice = Pick<
  StoredRecord,
  "selected_deadline_label" | "selected_starts_at" | "selected_ends_at" | "deadlines" | "applied_at"
>;

/** 되돌릴 마감 모두. 찜만 했으면 없다. 앞서 저장해 둔 기록에는 하나만 있다. */
export function pickedOf(choice: SavedChoice | null): ChosenDeadline[] | undefined {
  if (!choice?.selected_ends_at) return undefined;
  const one: SavedDeadline = {
    label: choice.selected_deadline_label,
    starts_at: choice.selected_starts_at,
    ends_at: choice.selected_ends_at,
    done_at: choice.applied_at,
  };
  const picked = choice.deadlines?.length ? choice.deadlines : [one];
  return picked.map((d) => ({ ...d, starts_at: d.starts_at || null }) as ChosenDeadline);
}

/**
 * 찜을 빼고 `되돌리기`를 띄운다. 등록한 마감과 끝낸 때까지 되돌린다.
 * 서버가 지우면서 돌려준 기록으로 되돌린다. 화면이 아는 기록(`known`)의 날은 지금 공지의 날이라, 등록할 때의
 * 날과 다를 수 있다. 그것으로 적으면 바뀐 마감을 알리지 못한다. 서버의 답을 잃었을 때만 쓴다.
 * 그사이 같은 공지를 다시 눌렀거나 로그아웃했으면 되돌리지 않는다. 나중에 누른 것이 이긴다.
 */
export function useRemoveSaved(onRestoring?: (noticeId: string) => void) {
  const qc = useQueryClient();
  const { mutateAsync: save } = useSaveNotice();
  const toast = useToast();

  const restore = useCallback(
    async (notice: NoticeSummary, choice: SavedChoice | null) => {
      onRestoring?.(notice.id);
      const mine = watchNotice(qc, notice.id);
      try {
        const saving = save({
          noticeId: notice.id,
          deadlines: pickedOf(choice),
          notice: { ...notice, bookmarked: false },
        });
        mine.count();
        await saving;
        if (choice?.applied_at && !choice.selected_ends_at && mine.isLast()) {
          // 마감을 모르던 때에 신청했다고만 적은 찜이다. 등록한 마감이 없어 그때를 따로 되돌린다
          await api.restoreApplied(notice.id, choice.applied_at);
          void qc.invalidateQueries({ queryKey: ["bookmarks"] });
        }
      } catch (error) {
        if (error instanceof NotAgreed || !mine.isLast()) return;
        toast("되돌리지 못했어요.", {
          failed: true,
          action: {
            label: "다시 시도",
            onClick: () => {
              if (mine.isLast()) void restore(notice, choice);
            },
          },
        });
      }
    },
    [onRestoring, qc, save, toast],
  );

  return useCallback(
    async function remove(notice: NoticeSummary, known?: SavedChoice): Promise<void> {
      const mine = watchNotice(qc, notice.id);
      const cached = qc.getQueryData<{ items: BookmarkRecord[] }>(["bookmarks"]);
      const before = known ?? findRecord(cached?.items, notice.id);
      const removing = save({ noticeId: notice.id, remove: true, notice });
      mine.count();
      let undone = false;

      const undo = async () => {
        if (!mine.isLast()) return;
        undone = true;
        try {
          const record = await removing;
          // 다른 기기에서 끝냈거나 마감이 바뀌었을 수 있어 서버가 지우며 준 기록을 쓴다. 거기 없는 시작 시각만 화면이 알던 것이다
          const starts = new Map(before?.deadlines?.map((d) => [d.ends_at, d.starts_at]));
          const deadlines = record?.deadlines?.map((d) => ({ ...d, starts_at: starts.get(d.ends_at) }));
          if (mine.isLast()) await restore(notice, record && { ...record, deadlines });
        } catch (error) {
          if (error instanceof ApiError) return; // 서버가 빼지 못했으니 찜이 그대로 있다
          // 답만 잃었다면 서버에서는 빠졌을 수 있다
          const left = await api.getBookmarks().catch(() => null);
          const kept = left?.items.some((b) => isRecordOf(b, notice.id));
          if (!kept && mine.isLast()) await restore(notice, before);
        }
      };

      toast("찜한 공지에서 뺐어요.", {
        action: { label: "되돌리기", onClick: () => void undo() },
      });
      try {
        await removing;
      } catch {
        if (undone || !mine.isLast()) return;
        toast("찜한 공지에서 빼지 못했어요.", {
          failed: true,
          action: {
            label: "다시 시도",
            onClick: () => {
              if (mine.isLast()) void remove(notice, known);
            },
          },
        });
      }
    },
    [qc, restore, save, toast],
  );
}
