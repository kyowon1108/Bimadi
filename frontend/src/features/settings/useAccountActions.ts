"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { forgetPendingSaves } from "@/features/notices/useSaveNotice";
import { forgetPendingWatches } from "@/features/notices/useUpcomingWatches";
import { forgetDevice, turnDeviceOff } from "@/features/reminders/pushDevice";
import { rememberSavedCount } from "@/features/saved/savedCount";
import { api } from "@/shared/api/client";
import { forgetLastSeen } from "@/shared/lib/lastSeen";
import { useToast } from "@/shared/ui/Toast";

type Me = Awaited<ReturnType<typeof api.getMe>>;

const ACCOUNT_KEYS = [
  "push",
  "me",
  "notices",
  "search",
  "notice",
  "notice-related",
  "bookmarks",
  "calendar",
  "upcoming-watches",
  "themes",
  "theme",
  "term",
] as const;

const RESYNC_KEYS = [
  "push",
  "notices",
  "search",
  "notice",
  "notice-related",
  "bookmarks",
  "upcoming-watches",
  "themes",
  "theme",
  "term",
] as const;

/** 로그아웃·탈퇴·손님 정보 지우기. 진행 중인 찜 저장은 forgetPendingSaves로 비운다. */
export function useAccountActions(onResetLocal: () => void) {
  const qc = useQueryClient();
  const toast = useToast();
  const [leaving, setLeaving] = useState(false);

  const resync = () => {
    for (const key of RESYNC_KEYS) {
      qc.invalidateQueries({ queryKey: [key] });
    }
  };

  const clearAccountCache = () => {
    forgetLastSeen();
    rememberSavedCount(0);
    forgetPendingSaves(qc);
    forgetPendingWatches(qc);
    setLeaving(false);
    onResetLocal();
    qc.setQueryData<Me>(["me"], { authenticated: false, student: null });
    qc.setQueryData(["bookmarks"], { items: [] });
    qc.setQueryData(["upcoming-watches"], { ids: [] });
    // 로그아웃하기 전에 보낸 요청의 답이 뒤늦게 와서 지운 찜을 되살리지 않게 한다
    for (const key of ACCOUNT_KEYS) void qc.cancelQueries({ queryKey: [key] });
    // 지금 화면에 없는 것은 다시 받지 않으므로 지운다. 남겨 두면 떠날 때 이 탭에 다시 적힌다
    for (const key of ["notices", "search", "notice", "notice-related", "calendar", "upcoming-watches", "themes", "theme", "term"]) {
      qc.removeQueries({ queryKey: [key], type: "inactive" });
    }
    for (const key of ACCOUNT_KEYS) {
      qc.invalidateQueries({ queryKey: [key] });
    }
  };

  const logoutMut = useMutation({
    mutationFn: async () => {
      // 로그아웃한 기기로 알림이 오지 않게 먼저 끈다. 끄지 못해도 브라우저의 등록은 없앤다
      await turnDeviceOff().catch(forgetDevice);
      // 먼저 보낸 `me`의 답이 로그아웃보다 늦게 오면 새 로그인 쿠키가 되살아난다
      const asking = qc.getQueryCache().find({ queryKey: ["me"] })?.promise?.catch(() => {});
      await Promise.race([asking, new Promise((done) => setTimeout(done, 1500))]);
      return api.logout();
    },
    onMutate: () => {
      forgetPendingSaves(qc);
      forgetPendingWatches(qc);
    },
    onSuccess: clearAccountCache,
    onError: () => {
      resync();
      toast("로그아웃하지 못했어요", { failed: true });
    },
  });

  const deleteMut = useMutation({
    mutationFn: async () => {
      const done = await api.deleteAccount();
      await forgetDevice();
      return done;
    },
    onMutate: () => {
      forgetPendingSaves(qc);
      forgetPendingWatches(qc);
    },
    onSuccess: clearAccountCache,
    onError: () => {
      setLeaving(false);
      resync();
      toast("지우지 못했어요", { failed: true });
    },
  });

  return {
    leaving,
    openLeave: () => setLeaving(true),
    closeLeave: () => setLeaving(false),
    logout: () => logoutMut.mutate(),
    logoutPending: logoutMut.isPending,
    confirmDelete: () => deleteMut.mutate(),
    deletePending: deleteMut.isPending,
  };
}
