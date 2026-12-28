import type { QueryClient } from "@tanstack/react-query";
import type { NoticeSummary } from "@/shared/api/types";
import {
  applySnapshotToCache,
  applySnapshotToSingleQuery,
  type BookmarkSnapshot,
  isNoticeFeedQueryKey,
  isProtectedQuery,
  readSnapshotFromCache,
} from "./saveCache";
import { clearInFlightEnsure } from "./saveTransport";

interface OpTicket {
  opSeq: number;
  epoch: number;
  target: BookmarkSnapshot;
  prevTail: Promise<void>;
  releaseTurn: () => void;
}

interface NoticeSlot {
  latestSeq: number;
  confirmed: BookmarkSnapshot;
  desired: BookmarkSnapshot;
  pendingCount: number;
  tail: Promise<void>;
  tickets: OpTicket[];
}

interface SaveStore {
  slots: Map<string, NoticeSlot>;
  totalPending: number;
  bookmarksDirty: boolean;
  refetchBookmarks: boolean;
  epoch: number;
  /** 공지마다 지금까지 누른 횟수. 자리(slot)와 달리 비우지 않는다. */
  presses: Map<string, number>;
  staleFetches: Map<string, Set<string>>;
  subscribed: boolean;
}

const saveStores = new WeakMap<QueryClient, SaveStore>();

export function getStore(qc: QueryClient): SaveStore {
  let store = saveStores.get(qc);
  if (!store) {
    store = {
      slots: new Map(),
      totalPending: 0,
      bookmarksDirty: false,
      refetchBookmarks: false,
      epoch: 0,
      presses: new Map(),
      staleFetches: new Map(),
      subscribed: false,
    };
    saveStores.set(qc, store);
  }
  return store;
}

function hasStaleReference(store: SaveStore, noticeId: string): boolean {
  for (const ids of store.staleFetches.values()) {
    if (ids.has(noticeId)) return true;
  }
  return false;
}

function cleanupSlotIfIdle(store: SaveStore, noticeId: string) {
  const slot = store.slots.get(noticeId);
  if (!slot || slot.pendingCount > 0) return;
  if (!hasStaleReference(store, noticeId)) store.slots.delete(noticeId);
}

function ensureCacheGuard(qc: QueryClient, store: SaveStore) {
  if (store.subscribed) return;
  store.subscribed = true;
  qc.getQueryCache().subscribe((event) => {
    if (event.type !== "updated") return;
    const query = event.query;
    if (event.action.type === "error") {
      const removed = store.staleFetches.get(query.queryHash);
      if (removed) {
        store.staleFetches.delete(query.queryHash);
        for (const id of removed) cleanupSlotIfIdle(store, id);
      }
      return;
    }
    if (event.action.type !== "success" || event.action.manual) return;
    const root = query.queryKey[0];
    if (
      !isNoticeFeedQueryKey(query.queryKey) &&
      root !== "notice" &&
      root !== "notice-related" &&
      root !== "bookmarks" &&
      root !== "theme" &&
      root !== "themes"
    ) {
      return;
    }

    const staleIds = store.staleFetches.get(query.queryHash);
    const idsToApply = new Set<string>();
    for (const [id, slot] of store.slots) {
      if (slot.pendingCount > 0) idsToApply.add(id);
    }
    if (staleIds) {
      for (const id of staleIds) idsToApply.add(id);
      store.staleFetches.delete(query.queryHash);
    }
    for (const id of idsToApply) {
      const slot = store.slots.get(id);
      if (!slot) continue;
      const snap = slot.pendingCount > 0 ? slot.desired : slot.confirmed;
      applySnapshotToSingleQuery(qc, query.queryKey, id, snap);
      cleanupSlotIfIdle(store, id);
    }
    if (root === "bookmarks" && store.refetchBookmarks) {
      store.refetchBookmarks = false;
      queueMicrotask(() => void qc.invalidateQueries({ queryKey: ["bookmarks"] }));
    }
  });
}

/**
 * 지금 오가는 응답에는 방금 누른 것이 빠져 있을 수 있다. 끊지 않고 표시해 두었다가
 * 도착했을 때 그 공지의 상태만 다시 입힌다. 누른 순간과 저장이 끝난 순간에 부른다.
 */
function protectInFlightQueries(qc: QueryClient, store: SaveStore, noticeId: string) {
  const fetching = qc
    .getQueryCache()
    .findAll({ predicate: (q) => q.state.fetchStatus !== "idle" && isProtectedQuery(q, noticeId) });
  for (const query of fetching) {
    const ids = store.staleFetches.get(query.queryHash) ?? new Set<string>();
    ids.add(noticeId);
    store.staleFetches.set(query.queryHash, ids);
  }
}

/** 모든 저장이 끝나면 찜한 목록을 서버와 맞춘다. 첫 로딩 중이면 도착한 뒤에 한 번 더 받는다. */
function syncBookmarks(qc: QueryClient, store: SaveStore) {
  if (store.totalPending > 0 || !store.bookmarksDirty) return;
  store.bookmarksDirty = false;
  const query = qc.getQueryCache().find({ queryKey: ["bookmarks"] });
  if (query && query.state.fetchStatus !== "idle") {
    if (query.state.data === undefined) {
      store.refetchBookmarks = true;
      return;
    }
    if (query.isActive()) {
      const ids = store.staleFetches.get(query.queryHash);
      store.staleFetches.delete(query.queryHash);
      for (const id of ids ?? []) cleanupSlotIfIdle(store, id);
    }
  }
  void qc.invalidateQueries({ queryKey: ["bookmarks"] });
}

/** 내 정보를 지우거나 로그아웃할 때 부른다. 줄 서 있던 찜하기·신청 상태 변경을 모두 버린다. */
export function forgetPendingSaves(qc: QueryClient) {
  const store = getStore(qc);
  store.epoch += 1;
  clearInFlightEnsure(qc);
  store.slots.clear();
  store.staleFetches.clear();
  store.totalPending = 0;
  store.bookmarksDirty = false;
  store.refetchBookmarks = false;
}

/**
 * 한 공지에서 내가 누른 것이 아직 마지막인지 본다. 요청을 보낼 때마다 `count`를 부른다.
 * 누름은 요청을 보낸 바로 뒤에 세어지므로, 보내기 전에 만들어 두고 몇 번 보냈는지로 견준다.
 */
export function watchNotice(qc: QueryClient, noticeId: string) {
  const store = getStore(qc);
  const { epoch } = store;
  let expected = store.presses.get(noticeId) ?? 0;
  return {
    count: () => {
      expected += 1;
    },
    isLast: () => store.epoch === epoch && (store.presses.get(noticeId) ?? 0) === expected,
  };
}

/** 연속 클릭 시 React 재렌더 전에도 가장 마지막 낙관적 찜 상태를 읽는다. */
export function getCurrentBookmarked(qc: QueryClient, noticeId: string, fallback: boolean): boolean {
  const slot = saveStores.get(qc)?.slots.get(noticeId);
  if (slot && slot.pendingCount > 0) return slot.desired.bookmarked;
  return fallback;
}

/** 저장이 오가는 동안에도 가장 마지막 낙관적 찜 기록을 읽는다. */
export function getCurrentBookmarkRecord(
  qc: QueryClient,
  noticeId: string,
  fallback: BookmarkSnapshot["bookmarkRecord"],
): BookmarkSnapshot["bookmarkRecord"] {
  const slot = saveStores.get(qc)?.slots.get(noticeId);
  if (slot && slot.pendingCount > 0) return slot.desired.bookmarkRecord;
  return fallback;
}

export function enqueueSlotOp(
  qc: QueryClient,
  store: SaveStore,
  noticeId: string,
  fallbackNotice: NoticeSummary | undefined,
  buildTarget: (slot: NoticeSlot) => BookmarkSnapshot,
): OpTicket {
  ensureCacheGuard(qc, store);
  let slot = store.slots.get(noticeId);
  if (!slot) {
    const confirmed = readSnapshotFromCache(qc, noticeId, fallbackNotice);
    slot = {
      latestSeq: 0,
      confirmed,
      desired: confirmed,
      pendingCount: 0,
      tail: Promise.resolve(),
      tickets: [],
    };
    store.slots.set(noticeId, slot);
  } else if (slot.pendingCount === 0) {
    slot.confirmed = readSnapshotFromCache(qc, noticeId, fallbackNotice);
  }

  store.presses.set(noticeId, (store.presses.get(noticeId) ?? 0) + 1);
  const target = buildTarget(slot);
  const opSeq = slot.latestSeq + 1;
  slot.latestSeq = opSeq;
  slot.desired = target;
  slot.pendingCount += 1;
  store.totalPending += 1;

  const prevTail = slot.tail;
  let releaseTurn!: () => void;
  slot.tail = new Promise<void>((resolve) => {
    releaseTurn = resolve;
  });
  const ticket: OpTicket = { opSeq, epoch: store.epoch, target, prevTail, releaseTurn };
  slot.tickets.push(ticket);

  protectInFlightQueries(qc, store, noticeId);
  applySnapshotToCache(qc, noticeId, target);
  return ticket;
}

export function finishSlotOp(
  qc: QueryClient,
  store: SaveStore,
  noticeId: string,
  slot: NoticeSlot,
  ticket: OpTicket,
  confirmedTarget: BookmarkSnapshot,
  failure: unknown,
) {
  slot.pendingCount -= 1;
  store.totalPending -= 1;
  const superseded = slot.latestSeq !== ticket.opSeq;
  store.bookmarksDirty = true; // 실패해도 서버와 맞춘다. 응답만 잃었을 수도 있다
  if (failure === undefined) {
    slot.confirmed = confirmedTarget;
    if (!superseded && confirmedTarget !== ticket.target) {
      slot.desired = confirmedTarget;
      applySnapshotToCache(qc, noticeId, confirmedTarget);
    }
  } else if (!superseded) {
    slot.desired = slot.confirmed;
    applySnapshotToCache(qc, noticeId, slot.confirmed);
  }

  if (slot.pendingCount === 0) {
    void qc.invalidateQueries({
      predicate: (q) => isNoticeFeedQueryKey(q.queryKey),
      refetchType: "none",
    });
    void qc.invalidateQueries({ queryKey: ["notice", noticeId], refetchType: "none" });
    void qc.invalidateQueries({ queryKey: ["notice-related"], refetchType: "none" });
    void qc.invalidateQueries({ queryKey: ["calendar"], refetchType: "none" });
    void qc.invalidateQueries({ queryKey: ["term"] }); // 찜한 공지와 신청한 때가 이번 학기 할 일이 된다
    protectInFlightQueries(qc, store, noticeId);
    cleanupSlotIfIdle(store, noticeId);
  }
  syncBookmarks(qc, store);
  if (failure !== undefined && !superseded) throw failure;
}
