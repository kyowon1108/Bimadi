"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { doneDay } from "@/features/term/termText";
import { NotAgreed } from "@/features/terms/agreement";
import { api } from "@/shared/api/client";
import type { DeadlineItem } from "@/shared/api/types";
import { BUTTON_PRIMARY, BUTTON_SECONDARY } from "@/shared/ui/buttons";
import { Checkbox } from "@/shared/ui/Checkbox";
import { ListRow, ListSection } from "@/shared/ui/List";
import { SKELETON_W, Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { useToast } from "@/shared/ui/Toast";
import { deadlineKey, findCachedNoticeSummary } from "./detail/detailHelpers";
import { SCHEDULE_GROUP_TITLE, scheduleGroupGap, ScheduleLineText } from "./detail/ScheduleLines";
import { findRecord, hasRegistered, registeredOf } from "./savedRecord";
import { pickedOf } from "./useRemoveSaved";
import type { ChosenDeadline } from "./saveCache";
import { watchNotice } from "./saveQueue";
import {
  buildPickerChoices,
  hasPickerSelectionChanged,
  hasRemovableRegistration,
  type PickerMode,
  resolveInitialPickerKeys,
} from "./schedulePickerModel";
import { groupSchedule } from "./scheduleGroups";
import { closeSchedulePicker, openSchedulePicker } from "./schedulePickerStore";
import { getCurrentBookmarkRecord, useSaveNotice } from "./useSaveNotice";

export interface SchedulePickerPane {
  /** 지금 보이는 것의 이름. 공지가 바뀌거나 마감을 받으면 달라진다. */
  step: string;
  title: string;
  footer: ReactNode;
  body: ReactNode;
}

/**
 * 단일 시트(`TermsGate`) 안에서 그릴 일정 창의 제목, 본문, 아래 단추를 만든다.
 * 약관 동의 창에서 넘어올 때도 같은 `<Sheet>` 안에서 제목과 내용만 바뀐다.
 */
export function useSchedulePickerPane({
  noticeId,
  seq,
  active,
  initial,
  onClose,
}: {
  noticeId: string;
  seq: number;
  active: boolean;
  initial: boolean;
  onClose: () => void;
}): SchedulePickerPane {
  const qc = useQueryClient();
  const router = useRouter();
  const save = useSaveNotice();
  const toast = useToast();

  const detail = useQuery({
    queryKey: ["notice", noticeId],
    queryFn: () => api.getNoticeDetail(noticeId),
    enabled: active && Boolean(noticeId),
  });

  const bookmarks = useQuery({
    queryKey: ["bookmarks"],
    queryFn: api.getBookmarks,
    enabled: active && Boolean(noticeId) && !initial,
  });

  const cachedSummary = useMemo(
    () => (noticeId ? (detail.data ?? findCachedNoticeSummary(qc, noticeId)) : null),
    [detail.data, noticeId, qc],
  );

  const queryRecord = useMemo(
    () => findRecord(bookmarks.data?.items, noticeId),
    [bookmarks.data?.items, noticeId],
  );
  const record = noticeId ? getCurrentBookmarkRecord(qc, noticeId, queryRecord) : null;

  const detailLoading = detail.isPending || (detail.isError && detail.isFetching);
  const bookmarksLoading =
    !initial &&
    record === null &&
    (bookmarks.isPending || (bookmarks.isError && bookmarks.isFetching));
  const loading = active && (detailLoading || bookmarksLoading);
  const failed =
    active &&
    !loading &&
    ((detail.isError && !detail.data) ||
      (!initial && record === null && bookmarks.isError && !bookmarks.data));

  const liveMode: PickerMode = initial ? "create" : hasRegistered(record) ? "edit" : "create";

  const [latched, setLatched] = useState<{
    seq: number;
    mode: PickerMode;
    baseKeys: string[];
    hadRemovable: boolean;
    prevDeadlines: ChosenDeadline[];
  }>({
    seq: 0,
    mode: "create",
    baseKeys: [],
    hadRemovable: false,
    prevDeadlines: [],
  });
  const [keys, setKeys] = useState<string[]>([]);
  const autoClosedSeqRef = useRef(0);

  const choices = useMemo(
    () => (active ? buildPickerChoices(detail.data, initial ? null : record) : []),
    [active, detail.data, initial, record],
  );
  const selectable = useMemo(() => choices.filter((c) => !c.doneAt), [choices]);

  useEffect(() => {
    if (!active) return;
    if (loading || failed || !detail.data) return;
    if (latched.seq === seq) return;

    const mode: PickerMode = initial ? "create" : hasRegistered(record) ? "edit" : "create";
    const built = buildPickerChoices(detail.data, initial ? null : record);
    const openSelectable = built.filter((c) => !c.doneAt);

    if (built.length === 0 || (mode === "create" && openSelectable.length === 0)) {
      if (autoClosedSeqRef.current !== seq) {
        autoClosedSeqRef.current = seq;
        onClose();
      }
      return;
    }

    const initKeys = resolveInitialPickerKeys(mode, built);
    setLatched({
      seq,
      mode,
      baseKeys: initKeys,
      hadRemovable: mode === "edit" && hasRemovableRegistration(record),
      prevDeadlines: (mode === "edit" && pickedOf(record)) || [],
    });
    setKeys(initKeys);
  }, [active, detail.data, failed, initial, latched.seq, loading, onClose, record, seq]);

  const isReady = latched.seq === seq && !loading && !failed;
  const mode: PickerMode = latched.seq === seq ? latched.mode : liveMode;
  const title = mode === "create" ? "일정을 등록할까요?" : "일정 수정";

  const submit = useCallback(
    async (deadlines: DeadlineItem[], submitMode: PickerMode) => {
      const targetId = noticeId;
      const targetNotice = detail.data ?? cachedSummary ?? undefined;
      onClose();
      if (!targetId) return;
      const mine = watchNotice(qc, targetId);
      const send = async () => {
        try {
          const saving = save.mutateAsync({
            noticeId: targetId,
            deadlines,
            notice: targetNotice,
          });
          mine.count();
          const before = await saving;
          if (!mine.isLast()) return;
          if (submitMode === "create") {
            toast("일정에 등록했어요.", {
              action: { label: "일정 보기", onClick: () => router.push("/schedule/") },
            });
            return;
          }
          const undo = async () => {
            if (!mine.isLast()) return;
            try {
              const restoring = save.mutateAsync({
                noticeId: targetId,
                // 화면의 날은 지금 공지의 날이다. 서버에 적혀 있던 날로 되돌려야 바뀐 것을 알릴 수 있다
                deadlines: pickedOf(before) ?? [],
                notice: targetNotice,
              });
              mine.count();
              await restoring;
            } catch (err) {
              if (err instanceof NotAgreed || !mine.isLast()) return;
              toast("되돌리지 못했어요.", {
                failed: true,
                action: { label: "다시 시도", onClick: () => void undo() },
              });
            }
          };
          toast(deadlines.length > 0 ? "일정을 수정했어요." : "일정에서 뺐어요.", {
            action: { label: "되돌리기", onClick: () => void undo() },
          });
        } catch (error) {
          if (error instanceof NotAgreed) return;
          toast(submitMode === "create" ? "등록하지 못했어요." : "저장하지 못했어요.", {
            failed: true,
            action: { label: "다시 시도", onClick: () => void send() },
          });
        }
      };
      await send();
    },
    [cachedSummary, detail.data, noticeId, onClose, qc, router, save, toast],
  );

  const expectedCount = useMemo(() => {
    const doneCount = initial
      ? 0
      : registeredOf(record).filter((d) => Boolean(d.done_at)).length;
    const openCount = cachedSummary?.open_deadline_count || 0;
    const raw = openCount + doneCount;
    return Math.min(5, Math.max(1, raw || 2));
  }, [cachedSummary?.open_deadline_count, initial, record]);

  const singleCreate =
    mode === "create" && (isReady ? selectable.length === 1 : expectedCount === 1);

  const pickedDeadlines = useMemo(
    () => selectable.filter((c) => keys.includes(c.key)).map((c) => c.deadline),
    [keys, selectable],
  );

  // 창에 보이지 않는 지난 등록. 했는지 아직 묻고 있으므로 고칠 때 함께 지우지 않는다
  const passed = latched.prevDeadlines.filter((d) => !choices.some((c) => c.key === deadlineKey(d)));

  const canSaveCreate = isReady && pickedDeadlines.length > 0;
  const canBulkCreate = isReady && selectable.length > 0;
  const canClearAll = isReady && (latched.hadRemovable || keys.length > 0);
  const canSaveEdit = isReady && hasPickerSelectionChanged(latched.baseKeys, keys);

  const footer: ReactNode = singleCreate ? (
    <button
      type="button"
      disabled={!canSaveCreate}
      onClick={() => void submit(pickedDeadlines, "create")}
      className={`${BUTTON_PRIMARY} pressable w-full whitespace-nowrap`}
    >
      일정 등록하기
    </button>
  ) : mode === "create" ? (
    <div className="grid grid-cols-2 gap-2.5">
      <button
        type="button"
        disabled={!canBulkCreate}
        onClick={() =>
          void submit(
            selectable.map((c) => c.deadline),
            "create",
          )
        }
        className={`${BUTTON_SECONDARY} pressable w-full whitespace-nowrap`}
      >
        일괄 등록
      </button>
      <button
        type="button"
        disabled={!canSaveCreate}
        onClick={() => void submit(pickedDeadlines, "create")}
        className={`${BUTTON_PRIMARY} pressable w-full whitespace-nowrap`}
      >
        일정 등록하기
      </button>
    </div>
  ) : (
    <div className="grid grid-cols-2 gap-2.5">
      <button
        type="button"
        disabled={!canClearAll}
        onClick={() => void submit([], "edit")}
        className={`${BUTTON_SECONDARY} pressable w-full whitespace-nowrap`}
      >
        모두 해제
      </button>
      <button
        type="button"
        disabled={!canSaveEdit}
        onClick={() => void submit([...pickedDeadlines, ...passed], "edit")}
        className={`${BUTTON_PRIMARY} pressable w-full whitespace-nowrap`}
      >
        저장
      </button>
    </div>
  );

  const body: ReactNode = loading ? (
    <SkeletonGroup label="마감 불러오는 중" className="divide-y divide-stroke-neutral-muted">
      {Array.from({ length: expectedCount }, (_, i) => (
        <div key={i} className="flex items-center justify-between gap-3 py-3.5">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <Skeleton className="h-[22px] w-[22px] shrink-0 !rounded-[6px]" />
            <Skeleton className="h-4 w-[60px] shrink-0 self-start" />
            <div className="min-w-0 flex-1">
              <div className="flex h-[22px] items-center">
                <Skeleton className={`h-4 ${SKELETON_W.short}`} />
              </div>
              <div className="flex h-[19px] items-center">
                <Skeleton className={`h-3.5 ${SKELETON_W.mid}`} />
              </div>
            </div>
          </div>
        </div>
      ))}
    </SkeletonGroup>
  ) : (
    <ListSection plain>
      {failed ? (
        <ListRow
          title="마감을 불러오지 못했어요"
          value="다시 시도"
          onClick={() => {
            void detail.refetch();
            if (!initial) void bookmarks.refetch();
          }}
        />
      ) : (
        <div>
          {groupSchedule(choices, (choice) => choice.deadline).map((group, idx) => (
            <div
              key={`${group.title}-${group.lines[0].item.key}`}
              role={group.title ? "group" : undefined}
              aria-label={group.title || undefined}
              className={scheduleGroupGap(idx, Boolean(group.title))}
            >
              {group.title && <p className={SCHEDULE_GROUP_TITLE}>{group.title}</p>}
              <div className="divide-y divide-stroke-neutral-muted">
                {group.lines.map((line) => {
                  const choice = line.item;
                  const isDone = Boolean(choice.doneAt);
                  const doneLabel = isDone ? doneDay(choice.doneAt) : "";
                  return (
                    <Checkbox
                      key={choice.key}
                      checked={isDone ? true : keys.includes(choice.key)}
                      disabled={isDone}
                      onChange={(on) => {
                        if (isDone) return;
                        setKeys((now) =>
                          on ? [...now, choice.key] : now.filter((k) => k !== choice.key),
                        );
                      }}
                      label={<ScheduleLineText line={line} />}
                      trailing={
                        isDone && (
                          <span className="text-[13px] font-semibold text-fg-neutral-muted tnum">
                            {doneLabel ? `${doneLabel} 완료` : "완료"}
                          </span>
                        )
                      }
                      className="py-1"
                    />
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </ListSection>
  );

  return { step: `${seq}${isReady}`, title, footer, body };
}

/**
 * 일정 창. 공지의 마감 가운데 일정에 둘 것을 고른다. 여는 곳은 어디든 공지 번호만 주면 된다.
 * 실제 시트는 `TermsGate`의 단일 창 하나만 써서 화면에 창이 중복되지 않는다.
 */
export function SchedulePicker({
  noticeId,
  open,
  onClose,
}: {
  noticeId: string;
  open: boolean;
  onClose: () => void;
}) {
  const ownerId = useId();
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open || !noticeId) {
      closeSchedulePicker({ ownerId });
      return;
    }
    openSchedulePicker({
      noticeId,
      ownerId,
      initial: false,
      onClose: () => onCloseRef.current(),
    });
    return () => {
      closeSchedulePicker({ ownerId });
    };
  }, [noticeId, open, ownerId]);

  return null;
}
