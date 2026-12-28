import type { Query, QueryClient, QueryKey } from "@tanstack/react-query";
import type {
  BookmarkRecord,
  BookmarkState,
  DeadlineItem,
  NoticeDetail,
  NoticeSummary,
  RelatedNoticesResponse,
  SavedDeadline,
  StudentProfile,
} from "@/shared/api/types";
import { deadlineStatus } from "@/shared/lib/format";
import { isRecordOf, registeredOf } from "./savedRecord";

export type MeResponse = { authenticated: boolean; student: StudentProfile | null };
type BookmarksResponse = { items: BookmarkRecord[] };

/** 일정에 등록할 마감. 뺐던 찜을 되돌릴 때는 끝냈던 때가 함께 온다 */
export type ChosenDeadline = DeadlineItem & { done_at?: string };

export interface SaveNoticeVars {
  noticeId: string;
  /** 일정에 등록할 마감 모두. 없으면 찜만 하고(등록한 것은 그대로), 빈 목록이면 모두 해제하고 찜은 남긴다 */
  deadlines?: ChosenDeadline[];
  remove?: boolean;
  /** 선택. 전달되면 ["bookmarks"] 캐시에도 즉시 반영한다. */
  notice?: NoticeSummary;
}

export interface BookmarkSnapshot {
  bookmarked: boolean;
  bookmarkRecord: BookmarkRecord | null;
  bookmarkIndex?: number;
}

function computeUnappliedBookmarkState(endsAt: string, noticeClosed: boolean): Exclude<BookmarkState, "applied"> {
  if (endsAt) return deadlineStatus(endsAt).isClosed || noticeClosed ? "past" : "open";
  return noticeClosed ? "past" : "undated";
}

/** 날만 적힌 마감은 그날 밤에 끝난다. */
function endKey(endsAt: string): string {
  return endsAt.length === 10 ? `${endsAt}T23:59` : endsAt;
}

/** 공지 목록(["notices", …])과 찾기 결과(["search", …]). 예정 공지와 지난 공지는 찜하지 않는다. */
export function isNoticeFeedQueryKey(queryKey: QueryKey): boolean {
  const [root, kind] = queryKey;
  return (root === "notices" || root === "search") && kind !== "upcoming" && kind !== "past";
}

/** 홈의 주제 칸(["themes"])과 주제 화면(["theme", id]). */
function isThemeQueryKey(queryKey: QueryKey): boolean {
  return queryKey[0] === "themes" || queryKey[0] === "theme";
}

export function isProtectedQuery(query: Query, noticeId: string): boolean {
  const root = query.queryKey[0];
  if (isNoticeFeedQueryKey(query.queryKey)) return true;
  if (root === "notice") return query.queryKey[1] === noticeId;
  return root === "notice-related" || root === "bookmarks" || isThemeQueryKey(query.queryKey);
}

function isNoticeSummaryLike(item: unknown): item is NoticeSummary {
  return (
    typeof item === "object" &&
    item !== null &&
    "id" in item &&
    "bookmarked" in item &&
    typeof (item as NoticeSummary).bookmarked === "boolean"
  );
}

function patchNoticeArray(
  list: unknown,
  noticeId: string,
  bookmarked: boolean,
): { changed: boolean; next: unknown } {
  if (!Array.isArray(list)) return { changed: false, next: list };
  let changed = false;
  const next = list.map((item) => {
    if (isNoticeSummaryLike(item) && item.id === noticeId && item.bookmarked !== bookmarked) {
      changed = true;
      return { ...item, bookmarked };
    }
    return item;
  });
  return changed ? { changed: true, next } : { changed: false, next: list };
}

function patchNoticesData(data: unknown, noticeId: string, bookmarked: boolean): unknown {
  if (!data || typeof data !== "object") return data;
  const record = data as { items?: unknown; notices?: unknown };
  const items = patchNoticeArray(record.items, noticeId, bookmarked);
  const notices = patchNoticeArray(record.notices, noticeId, bookmarked); // 찾기의 `전체` 응답
  if (!items.changed && !notices.changed) return data;
  return {
    ...record,
    ...(items.changed ? { items: items.next } : {}),
    ...(notices.changed ? { notices: notices.next } : {}),
  };
}

function patchSituations(list: unknown, noticeId: string, bookmarked: boolean): unknown {
  if (!Array.isArray(list)) return list;
  let changed = false;
  const next = list.map((item: { notice?: unknown }) => {
    const res = patchNoticeArray([item.notice], noticeId, bookmarked);
    if (!res.changed) return item;
    changed = true;
    return { ...item, notice: (res.next as unknown[])[0] };
  });
  return changed ? next : list;
}

/** 주제 화면은 notices와 상황마다의 notice에, 홈의 주제 칸은 lead.notices에 공지가 있다. */
function patchThemeData(data: unknown, noticeId: string, bookmarked: boolean): unknown {
  if (!data || typeof data !== "object") return data;
  const record = data as { notices?: unknown; situations?: unknown; lead?: unknown };
  const own = patchNoticeArray(record.notices, noticeId, bookmarked);
  const lead = record.lead ? patchThemeData(record.lead, noticeId, bookmarked) : record.lead;
  const situations = patchSituations(record.situations, noticeId, bookmarked);
  if (!own.changed && lead === record.lead && situations === record.situations) return data;
  return {
    ...record,
    ...(own.changed ? { notices: own.next } : {}),
    ...(record.lead ? { lead } : {}),
    ...(record.situations ? { situations } : {}),
  };
}

function patchRelatedData(data: unknown, noticeId: string, bookmarked: boolean): unknown {
  if (!data || typeof data !== "object") return data;
  const record = data as Partial<RelatedNoticesResponse>;
  const similar = patchNoticeArray(record.similar, noticeId, bookmarked);
  const sameSource = patchNoticeArray(record.same_source, noticeId, bookmarked);
  if (!similar.changed && !sameSource.changed) return data;
  return { ...record, similar: similar.next as NoticeSummary[], same_source: sameSource.next as NoticeSummary[] };
}

function patchBookmarksData(
  data: BookmarksResponse | undefined,
  noticeId: string,
  snapshot: BookmarkSnapshot,
): BookmarksResponse | undefined {
  if (!data || !Array.isArray(data.items)) return data;
  const existingIdx = data.items.findIndex((b) => isRecordOf(b, noticeId));
  if (!snapshot.bookmarked) {
    return existingIdx === -1 ? data : { ...data, items: data.items.filter((b) => !isRecordOf(b, noticeId)) };
  }
  const record = snapshot.bookmarkRecord;
  if (!record) return data;
  const nextRecord: BookmarkRecord = { ...record, notice: { ...record.notice, bookmarked: true } };
  if (existingIdx !== -1) {
    const prev = data.items[existingIdx];
    if (
      prev.selected_starts_at === nextRecord.selected_starts_at &&
      prev.selected_ends_at === nextRecord.selected_ends_at &&
      prev.selected_deadline_label === nextRecord.selected_deadline_label &&
      JSON.stringify(prev.deadlines) === JSON.stringify(nextRecord.deadlines) &&
      prev.applied_at === nextRecord.applied_at &&
      prev.state === nextRecord.state &&
      prev.notice.bookmarked
    ) {
      return data;
    }
    const items = [...data.items];
    items[existingIdx] = nextRecord;
    return { ...data, items };
  }
  const items = [...data.items];
  const at =
    typeof snapshot.bookmarkIndex === "number" && snapshot.bookmarkIndex >= 0 && snapshot.bookmarkIndex <= items.length
      ? snapshot.bookmarkIndex
      : 0;
  items.splice(at, 0, nextRecord);
  return { ...data, items };
}

export function applySnapshotToSingleQuery(
  qc: QueryClient,
  queryKey: QueryKey,
  noticeId: string,
  snapshot: BookmarkSnapshot,
) {
  const root = queryKey[0];
  if (isNoticeFeedQueryKey(queryKey)) {
    qc.setQueryData(queryKey, (old: unknown) => patchNoticesData(old, noticeId, snapshot.bookmarked));
  } else if (root === "notice" && queryKey[1] === noticeId) {
    qc.setQueryData<NoticeDetail>(queryKey, (old) =>
      old && old.id === noticeId && old.bookmarked !== snapshot.bookmarked
        ? { ...old, bookmarked: snapshot.bookmarked }
        : old,
    );
  } else if (root === "notice-related") {
    qc.setQueryData(queryKey, (old: unknown) => patchRelatedData(old, noticeId, snapshot.bookmarked));
  } else if (isThemeQueryKey(queryKey)) {
    qc.setQueryData(queryKey, (old: unknown) => patchThemeData(old, noticeId, snapshot.bookmarked));
  } else if (root === "bookmarks") {
    qc.setQueryData<BookmarksResponse>(queryKey, (old) => patchBookmarksData(old, noticeId, snapshot));
  }
}

export function applySnapshotToCache(qc: QueryClient, noticeId: string, snapshot: BookmarkSnapshot) {
  qc.setQueriesData(
    { predicate: (q) => isNoticeFeedQueryKey(q.queryKey) },
    (old: unknown) => patchNoticesData(old, noticeId, snapshot.bookmarked),
  );
  qc.setQueryData<NoticeDetail>(["notice", noticeId], (old) =>
    old && old.id === noticeId && old.bookmarked !== snapshot.bookmarked
      ? { ...old, bookmarked: snapshot.bookmarked }
      : old,
  );
  qc.setQueriesData(
    { queryKey: ["notice-related"] },
    (old: unknown) => patchRelatedData(old, noticeId, snapshot.bookmarked),
  );
  qc.setQueriesData(
    { predicate: (q) => isThemeQueryKey(q.queryKey) },
    (old: unknown) => patchThemeData(old, noticeId, snapshot.bookmarked),
  );
  qc.setQueryData<BookmarksResponse>(["bookmarks"], (old) => patchBookmarksData(old, noticeId, snapshot));
}

function findNoticeSummaryInCache(qc: QueryClient, noticeId: string): NoticeSummary | null {
  const detail = qc.getQueryData<NoticeDetail>(["notice", noticeId]);
  if (detail && detail.id === noticeId) return detail;

  const fromBookmarks = qc.getQueryData<BookmarksResponse>(["bookmarks"])?.items.find((b) => isRecordOf(b, noticeId))?.notice;
  if (fromBookmarks) return fromBookmarks;

  for (const [, data] of qc.getQueriesData<unknown>({ predicate: (q) => isNoticeFeedQueryKey(q.queryKey) })) {
    const { items, notices } = (data ?? {}) as { items?: unknown; notices?: unknown };
    const found = [items, notices].flat().find((x): x is NoticeSummary => isNoticeSummaryLike(x) && x.id === noticeId);
    if (found) return found;
  }

  for (const [, data] of qc.getQueriesData<RelatedNoticesResponse>({ queryKey: ["notice-related"] })) {
    const found = data?.similar?.find((n) => n.id === noticeId) ?? data?.same_source?.find((n) => n.id === noticeId);
    if (found) return found;
  }
  return null;
}

export function readSnapshotFromCache(
  qc: QueryClient,
  noticeId: string,
  fallbackNotice?: NoticeSummary,
): BookmarkSnapshot {
  const bookmarks = qc.getQueryData<BookmarksResponse>(["bookmarks"]);
  const bookmarkIndex = bookmarks?.items.findIndex((b) => isRecordOf(b, noticeId)) ?? -1;
  const bookmarkRecord = bookmarkIndex >= 0 && bookmarks ? bookmarks.items[bookmarkIndex] : null;
  const idx = bookmarkIndex >= 0 ? bookmarkIndex : undefined;

  // 누른 단추가 보여 주던 상태가 되돌아갈 자리다. 상세 캐시는 더 오래됐을 수 있다.
  if (fallbackNotice) return { bookmarked: fallbackNotice.bookmarked, bookmarkRecord, bookmarkIndex: idx };
  const detail = qc.getQueryData<NoticeDetail>(["notice", noticeId]);
  if (detail && detail.id === noticeId) return { bookmarked: detail.bookmarked, bookmarkRecord, bookmarkIndex: idx };
  const summary = findNoticeSummaryInCache(qc, noticeId);
  if (summary) return { bookmarked: summary.bookmarked, bookmarkRecord, bookmarkIndex: idx };
  return { bookmarked: bookmarkRecord !== null, bookmarkRecord, bookmarkIndex: idx };
}

export function buildTargetSnapshot(
  qc: QueryClient,
  vars: SaveNoticeVars,
  existingRecord: BookmarkRecord | null,
): BookmarkSnapshot {
  if (vars.remove) return { bookmarked: false, bookmarkRecord: null };
  const summary = vars.notice ?? findNoticeSummaryInCache(qc, vars.noticeId) ?? existingRecord?.notice ?? null;
  if (!summary) return { bookmarked: true, bookmarkRecord: existingRecord };

  const known = registeredOf(existingRecord);
  const isSame = (a: SavedDeadline, b: SavedDeadline) => a.label === b.label && a.ends_at === b.ends_at;
  const picked: SavedDeadline[] = vars.deadlines
    ? vars.deadlines.map((d) => ({ label: d.label, starts_at: d.starts_at ?? "", ends_at: d.ends_at, done_at: d.done_at ?? "" }))
    : known;
  // 끝낸 마감은 빼고 보내도 서버가 남긴다
  const kept = known.filter((d) => d.done_at);
  const deadlines = [...kept, ...picked]
    .filter((d, at, all) => all.findIndex((one) => isSame(one, d)) === at)
    .sort((a, b) => endKey(a.ends_at).localeCompare(endKey(b.ends_at)));
  const chosenDeadline =
    deadlines.find((d) => !d.done_at && !deadlineStatus(d.ends_at).isClosed) ?? deadlines.at(-1);
  const studentId = qc.getQueryData<MeResponse>(["me"])?.student?.id ?? existingRecord?.student_id ?? "";
  const startsAt = chosenDeadline?.starts_at ?? "";
  const endsAt = chosenDeadline?.ends_at || "";
  const doneAt = deadlines.map((d) => d.done_at ?? "").filter(Boolean).sort();
  // 마감을 모르던 때에 신청했다고 적은 찜만 등록한 마감 없이 끝낸 때가 있다
  const appliedAt = deadlines.length > 0 ? (doneAt[0] ?? "") : (existingRecord?.applied_at ?? "");
  const isDone = deadlines.length > 0 ? doneAt.length === deadlines.length : Boolean(appliedAt);
  const bookmarkRecord: BookmarkRecord = {
    student_id: studentId,
    notice_id: existingRecord?.notice_id ?? vars.noticeId,
    copy_ids: existingRecord?.copy_ids,
    is_registered: deadlines.length > 0,
    selected_deadline_label: chosenDeadline?.label || "원문 확인",
    selected_starts_at: startsAt,
    selected_ends_at: endsAt,
    deadlines: deadlines.map((d) => ({
      ...d,
      state: d.done_at ? "applied" : computeUnappliedBookmarkState(d.ends_at, summary.is_closed),
    })),
    memo: existingRecord?.memo ?? "",
    created_at: existingRecord?.created_at ?? new Date().toISOString(),
    applied_at: appliedAt,
    state: isDone
      ? "applied"
      : computeUnappliedBookmarkState(endsAt || summary.primary_deadline?.ends_at || "", summary.is_closed),
    notice: { ...summary, bookmarked: true },
  };
  return { bookmarked: true, bookmarkRecord };
}
