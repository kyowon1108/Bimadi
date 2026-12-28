"use client";

import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import type { ChosenDeadline } from "@/features/notices/saveCache";
import { ensureStudentNow, useSaveNotice } from "@/features/notices/useSaveNotice";
import { pushFailureText } from "@/features/reminders/pushFailure";
import { useReminder } from "@/features/reminders/useReminder";
import { NotAgreed } from "@/features/terms/agreement";
import { ApiError, api, isMissingError } from "@/shared/api/client";
import { dropFirstRequests } from "@/shared/api/firstRequests";
import type { TermStep, TermTask, TermView } from "@/shared/api/types";
import { nowInSeoul } from "@/shared/lib/format";
import { useToast } from "@/shared/ui/Toast";
import { hasOpened } from "./termText";

export const TERM_KEY = ["term"] as const;

export function useTerm() {
  return useQuery({ queryKey: TERM_KEY, queryFn: api.getTerm });
}

export function findTask(view: TermView | undefined, key: string | null): TermTask | null {
  if (!view || !key) return null;
  return [...view.now, ...view.waiting, ...view.finished].find((task) => task.key === key) ?? null;
}

/** 저장한다. 로그인이 만료됐으면 찜하기와 같이 이 기기의 손님으로 다시 한다. */
async function asStudent<T>(qc: QueryClient, send: () => Promise<T>): Promise<T> {
  await ensureStudentNow(qc);
  try {
    return await send();
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) throw error;
    qc.setQueryData(["me"], { authenticated: false, student: null });
    await ensureStudentNow(qc);
    return send();
  }
}

async function putTermFollow(key: string, follow: boolean): Promise<TermView> {
  dropFirstRequests();
  const res = await fetch("/api/v1/term/follow", {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key, follow }),
  });
  if (!res.ok) {
    let msg = `요청 실패 (HTTP ${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) msg = String(body.detail);
    } catch {
      // 응답 본문이 JSON이 아닐 때는 상태 코드만 남긴다
    }
    throw new ApiError(msg, res.status);
  }
  return (await res.json()) as TermView;
}

export interface Said {
  done: string;
  undone: string;
}

function isStepOpenNow(step: TermStep, now: string): boolean {
  if (step.done_at) return false;
  if (step.when) return hasOpened(step.when, now);
  return step.news !== null;
}

/** 서버 답을 기다리는 동안 체크 상태와 다음 단계가 바로 바뀌도록 캐시를 먼저 갱신한다. */
function optimisticPatchView(
  view: TermView,
  key: string,
  stepTitle: string,
  done: boolean,
  doneIso: string,
): TermView {
  const now = nowInSeoul();
  const all = [...view.now, ...view.waiting, ...view.finished];
  const patched = all.map((task): TermTask => {
    if (task.key !== key) return task;
    const steps = task.steps.map((s) =>
      s.title === stepTitle ? { ...s, done_at: done ? s.done_at || doneIso : "" } : s,
    );
    let current = steps.findIndex((s) => isStepOpenNow(s, now));
    if (current < 0) current = steps.findIndex((s) => !s.done_at && Boolean(s.ended_at));
    if (current < 0) {
      // 서버의 `is_over`를 모르므로 끝낼 때 이미 지나친 앞 단계로 되돌아가지 않는다.
      const startFrom = done ? Math.max(0, task.current) : 0;
      current = steps.findIndex((s, idx) => idx >= startFrom && !s.done_at);
    }
    const needsAnswer =
      current >= 0 && !isStepOpenNow(steps[current], now) && Boolean(steps[current].ended_at);
    const standing: TermTask["standing"] =
      current < 0
        ? "finished"
        : needsAnswer || isStepOpenNow(steps[current], now)
          ? "now"
          : "waiting";
    return {
      ...task,
      steps,
      current,
      needs_answer: needsAnswer,
      standing,
      is_mine: task.is_mine || steps.some((s) => Boolean(s.done_at)),
    };
  });

  const nowList = patched.filter((t) => t.standing === "now");
  const waitingList = patched.filter((t) => t.standing === "waiting");
  const finishedList = patched.filter((t) => t.standing === "finished");
  return {
    ...view,
    now: nowList,
    waiting: waitingList,
    finished: finishedList,
    total: nowList.length + waitingList.length + finishedList.length,
    done: finishedList.length,
  };
}

/**
 * 단계 완료 체크를 켜고 끈다.
 * 화면에 체크 줄이 그대로 남으므로 따로 취소·되돌리기 알림을 띄우지 않고, 실패하면 원래대로 돌리고 알린다.
 * 답이 오기 전에 다시 누른 것은 받지 않아 두 단계가 한꺼번에 넘어가지 않는다.
 */
export function useMarkStep() {
  const qc = useQueryClient();
  const toast = useToast();
  const busy = useRef(false);
  const [pending, setPending] = useState(false);

  const mark = useCallback(
    async (
      task: Pick<TermTask, "key" | "steps">,
      step: string,
      done: boolean,
      { at = "", said }: { at?: string; said?: Said } = {},
    ): Promise<void> => {
      if (busy.current) return;
      busy.current = true;
      setPending(true);
      const snapshot = qc.getQueryData<TermView>(TERM_KEY);
      const optimisticAt = at || new Date().toISOString();
      if (snapshot) {
        qc.setQueryData(
          TERM_KEY,
          optimisticPatchView(snapshot, task.key, step, done, optimisticAt),
        );
      }
      try {
        const view = await asStudent(qc, () =>
          api.markTermStep({ key: task.key, step, done, ...(at ? { at } : {}) }),
        );
        await qc.cancelQueries({ queryKey: TERM_KEY });
        qc.setQueryData(TERM_KEY, view);
        void qc.invalidateQueries({ queryKey: ["bookmarks"] });
        if (said) {
          toast(done ? said.done : said.undone);
        }
      } catch (error) {
        if (snapshot) qc.setQueryData(TERM_KEY, snapshot);
        void qc.invalidateQueries({ queryKey: TERM_KEY });
        if (error instanceof NotAgreed) return;
        toast("저장하지 못했어요.", {
          failed: true,
          action: { label: "다시 시도", onClick: () => void mark(task, step, done, { at, said }) },
        });
      } finally {
        busy.current = false;
        setPending(false);
      }
    },
    [qc, toast],
  );

  return { mark, pending };
}

/** 아직 공지가 없는 학기 할 일(예: 등록금 납부)의 공고 알림을 켜고 끈다. */
export function useFollowTask() {
  const qc = useQueryClient();
  const reminder = useReminder();
  const toast = useToast();
  const busy = useRef(false);
  const [pending, setPending] = useState(false);

  const toggleFollow = useCallback(
    async (key: string, nextOn: boolean): Promise<void> => {
      if (busy.current) return;
      busy.current = true;
      setPending(true);
      try {
        if (nextOn) {
          const pushResult = await reminder.ensureOn();
          if (pushResult !== "on") {
            const msg = pushFailureText(pushResult);
            if (msg) toast(msg, { failed: true });
            return;
          }
        }
        const view = await asStudent(qc, () => putTermFollow(key, nextOn));
        await qc.cancelQueries({ queryKey: TERM_KEY });
        qc.setQueryData(TERM_KEY, view);
      } catch (error) {
        if (error instanceof NotAgreed) return;
        toast(nextOn ? "알림을 켜지 못했어요." : "알림을 끄지 못했어요.", {
          failed: true,
          action: { label: "다시 시도", onClick: () => void toggleFollow(key, nextOn) },
        });
      } finally {
        busy.current = false;
        setPending(false);
      }
    },
    [qc, reminder, toast],
  );

  return {
    toggleFollow,
    pending,
    ready: reminder.ready,
    deviceOn: reminder.on,
    guide: reminder.guide,
    closeGuide: reminder.closeGuide,
  };
}

/** 마감이 지난 일에서 `신청 안 함`을 눌렀을 때 이 일에 등록한 마감만 풀고 찜은 남긴다. */
export function useDismissTask() {
  const qc = useQueryClient();
  const { mutateAsync: save } = useSaveNotice();
  const toast = useToast();
  const busy = useRef(false);
  const [dismissing, setDismissing] = useState(false);

  const dismiss = useCallback(
    async (task: Pick<TermTask, "key" | "saved_ids">, step = ""): Promise<void> => {
      if (busy.current || task.saved_ids.length === 0) return;
      busy.current = true;
      setDismissing(true);
      try {
        const { items } = await qc.ensureQueryData({
          queryKey: ["bookmarks"],
          queryFn: api.getBookmarks,
        });
        const before = items.filter((item) => task.saved_ids.includes(item.notice_id));
        const view = await asStudent(qc, () => api.giveUpTask(task.key, step));
        await qc.cancelQueries({ queryKey: TERM_KEY });
        qc.setQueryData(TERM_KEY, view);
        void qc.invalidateQueries({ queryKey: ["bookmarks"] });

        const restore = async () => {
          try {
            await Promise.all(
              before.map((item) =>
                save({
                  noticeId: item.notice_id,
                  deadlines: (item.deadlines ?? []).map(
                    (d) => ({ ...d, starts_at: d.starts_at || null }) as ChosenDeadline,
                  ),
                  notice: item.notice,
                }),
              ),
            );
          } catch (error) {
            if (error instanceof NotAgreed) return;
            toast("되돌리지 못했어요.", {
              failed: true,
              action: { label: "다시 시도", onClick: () => void restore() },
            });
          }
        };

        toast("일정에서 뺐어요.", {
          action: { label: "되돌리기", onClick: () => void restore() },
        });
      } catch (error) {
        if (error instanceof NotAgreed) return;
        if (isMissingError(error)) {
          void qc.invalidateQueries({ queryKey: TERM_KEY });
          void qc.invalidateQueries({ queryKey: ["bookmarks"] });
          return;
        }
        toast("저장하지 못했어요.", {
          failed: true,
          action: { label: "다시 시도", onClick: () => void dismiss(task, step) },
        });
      } finally {
        busy.current = false;
        setDismissing(false);
      }
    },
    [qc, save, toast],
  );

  return { dismiss, dismissing };
}
