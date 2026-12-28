"use client";

import { NotAgreed } from "@/features/terms/agreement";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { ensureStudentNow } from "@/features/notices/useSaveNotice";
import { useToast } from "@/shared/ui/Toast";
import {
  isDeviceOn,
  PushBlocked,
  PushDismissed,
  type PushSupport,
  pushSupport,
  turnDeviceOff,
  turnDeviceOn,
} from "./pushDevice";

export const REMINDER_KEY = ["push"] as const;
const WATCHES_KEY = ["upcoming-watches"] as const;

interface ReminderState {
  support: PushSupport;
  on: boolean;
}

export type EnsurePushResult = "on" | "guide" | "dismissed" | "blocked" | "none" | "failed";

async function readState(): Promise<ReminderState> {
  const support = pushSupport();
  return { support, on: support === "ready" && (await isDeviceOn().catch(() => false)) };
}

/** 이 기기의 마감 알림. 마이, 찜, 미리 챙길 일정이 함께 쓴다. */
export function useReminder() {
  const qc = useQueryClient();
  const toast = useToast();
  const [guide, setGuide] = useState(false);
  const { data } = useQuery({ queryKey: REMINDER_KEY, queryFn: readState, staleTime: 0, refetchInterval: false });

  const change = useMutation({
    mutationFn: (next: boolean) => (next ? turnDeviceOn(() => ensureStudentNow(qc)) : turnDeviceOff()),
    onSuccess: (_done, next) => {
      qc.setQueryData<ReminderState>(REMINDER_KEY, { support: "ready", on: next });
      if (!next) qc.setQueryData(WATCHES_KEY, { ids: [] });
      void qc.invalidateQueries({ queryKey: WATCHES_KEY });
      void qc.invalidateQueries({ queryKey: ["term"] }); // 할 일의 `알림 켠 공지`도 함께 바뀐다
    },
    onError: (error, next) => {
      void qc.invalidateQueries({ queryKey: REMINDER_KEY });
      if (error instanceof NotAgreed) return;
      if (error instanceof PushBlocked || error instanceof PushDismissed) return; // 줄의 설명이 바뀌거나 창을 그냥 닫았다
      toast(next ? "알림을 켜지 못했어요." : "알림을 끄지 못했어요.", {
        failed: true,
        action: { label: "다시 시도", onClick: () => change.mutate(next) },
      });
    },
  });

  /** 알림이 꺼져 있으면 먼저 이 기기 알림을 켠다. 누른 직후 권한을 묻도록 캐시가 있으면 바로 진행한다. */
  const ensureOn = useCallback(async (): Promise<EnsurePushResult> => {
    const support = pushSupport();
    if (support === "home-screen" || support === "in-app") {
      setGuide(true);
      return "guide";
    }
    if (support === "blocked") return "blocked";
    if (support === "none") return "none";

    const cached = qc.getQueryData<ReminderState>(REMINDER_KEY);
    const alreadyOn = cached !== undefined ? cached.on : await isDeviceOn().catch(() => false);
    if (alreadyOn) return "on";

    try {
      await turnDeviceOn(() => ensureStudentNow(qc));
      qc.setQueryData<ReminderState>(REMINDER_KEY, { support: "ready", on: true });
      return "on";
    } catch (error) {
      void qc.invalidateQueries({ queryKey: REMINDER_KEY });
      if (error instanceof PushBlocked) return "blocked";
      if (error instanceof PushDismissed || error instanceof NotAgreed) return "dismissed";
      return "failed";
    }
  }, [qc]);

  const openGuide = useCallback(() => setGuide(true), []);
  const closeGuide = useCallback(() => setGuide(false), []);

  return {
    ready: data !== undefined,
    support: data?.support ?? "ready",
    on: data?.on ?? false,
    busy: change.isPending,
    guide,
    openGuide,
    closeGuide,
    ensureOn,
    toggle: (next: boolean) => {
      if (data?.support === "home-screen" || data?.support === "in-app") setGuide(true);
      else change.mutate(next);
    },
  };
}

export type Reminder = ReturnType<typeof useReminder>;
