"use client";

import { NotAgreed } from "@/features/terms/agreement";
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useSyncExternalStore } from "react";
import { pushSupport } from "@/features/reminders/pushDevice";
import { type EnsurePushResult, useReminder } from "@/features/reminders/useReminder";
import { ApiError, api } from "@/shared/api/client";
import type { UpcomingWatchesResponse } from "@/shared/api/types";
import { useToast } from "@/shared/ui/Toast";
import { ensureStudentNow } from "./useSaveNotice";

export const UPCOMING_WATCHES_KEY = ["upcoming-watches"] as const;

interface WatchSlot {
  confirmed: boolean;
  running: boolean;
}

interface WatchStore {
  epoch: number;
  slots: Map<string, WatchSlot>;
  staleFetches: Map<string, Set<string>>;
  listeners: Set<() => void>;
  subscribed: boolean;
}

const stores = new WeakMap<QueryClient, WatchStore>();

function getWatchStore(qc: QueryClient): WatchStore {
  let store = stores.get(qc);
  if (!store) {
    store = {
      epoch: 0,
      slots: new Map(),
      staleFetches: new Map(),
      listeners: new Set(),
      subscribed: false,
    };
    stores.set(qc, store);
  }
  return store;
}

function emitWatchStore(store: WatchStore) {
  for (const listener of store.listeners) listener();
}

/** 내 정보를 지우거나 로그아웃할 때 진행 중인 알림 변경을 모두 버린다. */
export function forgetPendingWatches(qc: QueryClient) {
  const store = getWatchStore(qc);
  store.epoch += 1;
  store.slots.clear();
  store.staleFetches.clear();
  emitWatchStore(store);
}

function hasStaleWatchReference(store: WatchStore, id: string): boolean {
  for (const ids of store.staleFetches.values()) {
    if (ids.has(id)) return true;
  }
  return false;
}

function cleanupWatchSlotIfIdle(store: WatchStore, id: string) {
  const slot = store.slots.get(id);
  if (!slot || slot.running) return;
  if (!hasStaleWatchReference(store, id)) store.slots.delete(id);
}

function protectInFlightWatchQueries(qc: QueryClient, store: WatchStore, id: string) {
  const fetching = qc
    .getQueryCache()
    .findAll({ queryKey: UPCOMING_WATCHES_KEY, predicate: (q) => q.state.fetchStatus !== "idle" });
  for (const query of fetching) {
    const ids = store.staleFetches.get(query.queryHash) ?? new Set<string>();
    ids.add(id);
    store.staleFetches.set(query.queryHash, ids);
  }
}

function overlaySlotsOntoCache(qc: QueryClient, store: WatchStore, baseIds: string[]) {
  const set = new Set(baseIds);
  for (const [slotId, slot] of store.slots) {
    if (slot.confirmed) set.add(slotId);
    else set.delete(slotId);
  }
  qc.setQueryData<UpcomingWatchesResponse>(UPCOMING_WATCHES_KEY, { ids: Array.from(set) });
}

/**
 * 먼저 보낸 GET 응답이 뒤늦게 도착해 방금 바뀐 종 상태를 덮어쓰지 않도록
 * 확정된 변경을 다시 입힌다.
 */
function ensureWatchCacheGuard(qc: QueryClient, store: WatchStore) {
  if (store.subscribed) return;
  store.subscribed = true;
  qc.getQueryCache().subscribe((event) => {
    if (event.type !== "updated") return;
    if (event.query.queryKey[0] !== UPCOMING_WATCHES_KEY[0]) return;
    if (event.action.type === "error") {
      const removed = store.staleFetches.get(event.query.queryHash);
      if (removed) {
        store.staleFetches.delete(event.query.queryHash);
        for (const id of removed) cleanupWatchSlotIfIdle(store, id);
      }
      return;
    }
    if (event.action.type !== "success" || event.action.manual) return;
    const staleIds = store.staleFetches.get(event.query.queryHash);
    if (store.slots.size === 0 && !staleIds) return;
    const data = event.query.state.data as UpcomingWatchesResponse | undefined;
    overlaySlotsOntoCache(qc, store, data?.ids ?? []);
    if (staleIds) {
      store.staleFetches.delete(event.query.queryHash);
      for (const id of staleIds) cleanupWatchSlotIfIdle(store, id);
    }
  });
}

function readConfirmedWatched(qc: QueryClient, store: WatchStore, id: string): boolean {
  const slot = store.slots.get(id);
  if (slot) return slot.confirmed;
  const cached = qc.getQueryData<UpcomingWatchesResponse>(UPCOMING_WATCHES_KEY);
  return cached?.ids.includes(id) ?? false;
}

export function isWatchBusy(qc: QueryClient, id: string | null | undefined): boolean {
  if (!id) return false;
  return Boolean(getWatchStore(qc).slots.get(id)?.running);
}

/** 권한 확인과 서버 저장이 끝날 때까지 눌린 상태를 보여 주기 위해 쓴다. */
export function useUpcomingWatchBusy(id: string | null | undefined): boolean {
  const qc = useQueryClient();
  const subscribe = useCallback(
    (listener: () => void) => {
      const store = getWatchStore(qc);
      store.listeners.add(listener);
      return () => {
        store.listeners.delete(listener);
      };
    },
    [qc],
  );
  return useSyncExternalStore(
    subscribe,
    () => isWatchBusy(qc, id),
    () => false,
  );
}

async function putWatchWithSessionRetry(
  qc: QueryClient,
  id: string,
  isCurrentEpoch: () => boolean,
): Promise<UpcomingWatchesResponse | null> {
  await ensureStudentNow(qc);
  if (!isCurrentEpoch()) return null;
  try {
    return await api.watchUpcoming(id);
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401) || !isCurrentEpoch()) throw err;
    qc.setQueryData(["me"], { authenticated: false, student: null });
    await ensureStudentNow(qc);
    if (!isCurrentEpoch()) return null;
    return await api.watchUpcoming(id);
  }
}

/** 해마다 올라오는 공지의 알림 받기 상태와 토글. 권한과 저장이 모두 끝난 뒤에만 켜짐으로 바뀐다. */
export function useUpcomingWatches() {
  const qc = useQueryClient();
  const reminder = useReminder();
  const toast = useToast();
  const { data } = useQuery({
    queryKey: UPCOMING_WATCHES_KEY,
    queryFn: api.getUpcomingWatches,
    retry: false,
  });

  const watchedIds = useMemo(() => new Set(data?.ids ?? []), [data?.ids]);

  const setWatched = useCallback(
    async (id: string, nextWatched: boolean) => {
      const store = getWatchStore(qc);
      if (store.slots.get(id)?.running) return;

      if (nextWatched) {
        const support = pushSupport();
        if (support === "home-screen" || support === "in-app") {
          reminder.openGuide();
          return;
        }
        if (support === "blocked") {
          toast("브라우저 설정에서 비마디의 알림을 허용해 주세요.", { failed: true });
          return;
        }
        if (support === "none") {
          toast("이 브라우저에서는 알림을 받을 수 없어요.", { failed: true });
          return;
        }
      }

      ensureWatchCacheGuard(qc, store);
      protectInFlightWatchQueries(qc, store, id);
      void qc.cancelQueries({ queryKey: UPCOMING_WATCHES_KEY });

      const confirmed = readConfirmedWatched(qc, store, id);
      if (confirmed === nextWatched) return;

      const slot: WatchSlot = { confirmed, running: true };
      store.slots.set(id, slot);
      emitWatchStore(store);

      const epoch = store.epoch;
      const isCurrentEpoch = () => store.epoch === epoch;

      const notifyPushFailure = (result: EnsurePushResult) => {
        if (result === "blocked") {
          toast("브라우저 설정에서 비마디의 알림을 허용해 주세요.", { failed: true });
        } else if (result === "none") {
          toast("이 브라우저에서는 알림을 받을 수 없어요.", { failed: true });
        } else if (result === "failed") {
          toast("알림을 켜지 못했어요.", {
            failed: true,
            action: { label: "다시 시도", onClick: () => void setWatched(id, true) },
          });
        }
        // "guide"는 HomeScreenGuide가 열렸고, "dismissed"(default)는 사용자가 창을 닫았으므로 안내 문구를 띄우지 않는다.
      };

      const notifyWatchError = (error: unknown, target: boolean) => {
        if (error instanceof NotAgreed) return;
        if (error instanceof ApiError && error.status === 404) {
          toast(error.message || "이 일정은 알림을 설정할 수 없어요.", { failed: true });
          return;
        }
        toast(target ? "알림을 켜지 못했어요." : "알림을 끄지 못했어요.", {
          failed: true,
          action: { label: "다시 시도", onClick: () => void setWatched(id, target) },
        });
      };

      try {
        if (nextWatched) {
          const pushResult = await reminder.ensureOn();
          if (!isCurrentEpoch()) return;
          if (pushResult !== "on") {
            notifyPushFailure(pushResult);
            return;
          }
          const res = await putWatchWithSessionRetry(qc, id, isCurrentEpoch);
          if (!res || !isCurrentEpoch()) return;
          slot.confirmed = true;
          overlaySlotsOntoCache(qc, store, res.ids);
          void qc.invalidateQueries({ queryKey: ["term"] });
        } else {
          let serverIds: string[];
          try {
            serverIds = (await api.unwatchUpcoming(id)).ids;
          } catch (err) {
            if (err instanceof ApiError && err.status === 401) {
              serverIds = [];
            } else {
              throw err;
            }
          }
          if (!isCurrentEpoch()) return;
          slot.confirmed = false;
          overlaySlotsOntoCache(qc, store, serverIds);
          void qc.invalidateQueries({ queryKey: ["term"] });
        }
      } catch (error) {
        if (!isCurrentEpoch()) return;
        notifyWatchError(error, nextWatched);
      } finally {
        if (isCurrentEpoch()) {
          // 앞에서 끊은 목록을 다시 받는다. 저장이 실패했을 때 켜 둔 것까지 꺼진 것으로 남지 않게 한다
          void qc.invalidateQueries({ queryKey: UPCOMING_WATCHES_KEY });
          slot.running = false;
          protectInFlightWatchQueries(qc, store, id);
          cleanupWatchSlotIfIdle(store, id);
          emitWatchStore(store);
        }
      }
    },
    [qc, reminder, toast],
  );

  const toggle = useCallback(
    (id: string) => {
      const store = getWatchStore(qc);
      if (store.slots.get(id)?.running) return;
      void setWatched(id, !readConfirmedWatched(qc, store, id));
    },
    [qc, setWatched],
  );

  const isWatched = useCallback((id: string) => watchedIds.has(id), [watchedIds]);
  const isBusy = useCallback((id: string) => isWatchBusy(qc, id), [qc]);

  return {
    isWatched,
    isBusy,
    toggle,
    guide: reminder.guide,
    closeGuide: reminder.closeGuide,
  };
}
