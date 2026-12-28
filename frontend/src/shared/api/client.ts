import { dropFirstRequests, takeFirstRequest } from "@/shared/api/firstRequests";
import type { Enrollment } from "@/shared/lib/profile";
import type {
  AnswerResponse,
  BookmarkRecord,
  CalendarResponse,
  FeedResponse,
  MealsResponse,
  MetaResponse,
  NoticeDetail,
  NoticeScope,
  NoticeSort,
  NoticeSourcesResponse,
  PastNoticesResponse,
  QuestionDetail,
  QuestionOverviewResponse,
  QuestionSearchResponse,
  RelatedNoticesResponse,
  ReportKind,
  StudentProfile,
  SuggestKind,
  SuggestResponse,
  TermView,
  UpcomingNoticesResponse,
  UpcomingWatchesResponse,
} from "./types";

/** 등록할 마감. 뺐던 찜을 되돌릴 때는 끝냈던 때도 함께 보낸다 */
export type PickedDeadline = { label: string; ends_at: string; done_at?: string };
export type SavedRecord = Omit<BookmarkRecord, "notice">;
/** 서버에 적혀 있던 찜. 지우거나 고치기 전의 것이라 지금의 상태가 없다 */
export type StoredRecord = Omit<SavedRecord, "state">;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** 다시 물어도 같은 답이 오는 요청. 바쁘거나 늦은 것(408, 429)은 다시 묻는다. */
export function isFinalError(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  return error.status >= 400 && error.status < 500 && error.status !== 408 && error.status !== 429;
}

export function isMissingError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

const READ_TIMEOUT_MS = 15_000;

/** 답이 오지 않거나 받다가 멎은 망에서 끝없이 기다리지 않는다. */
function withinTime<T>(reply: Promise<T>, giveUp: () => void): Promise<T> {
  let timer = 0;
  const late = new Promise<never>((_, reject) => {
    timer = window.setTimeout(() => {
      reject(new Error("응답이 늦어요"));
      giveUp();
    }, READ_TIMEOUT_MS);
  });
  return Promise.race([reply, late]).finally(() => window.clearTimeout(timer));
}

async function parseReply<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `요청 실패 (HTTP ${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) msg = String(body.detail);
    } catch {
      // ignore
    }
    throw new ApiError(msg, res.status);
  }
  return res.json() as Promise<T>;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const ask = (signal?: AbortSignal) =>
    fetch(url, {
      credentials: "include",
      signal,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
  if (init) {
    dropFirstRequests();
    return parseReply<T>(await ask());
  }
  const stop = new AbortController();
  const waiting = takeFirstRequest(url);
  const read = async () =>
    parseReply<T>(await (waiting ? waiting.catch(() => ask(stop.signal)) : ask(stop.signal)));
  return withinTime(read(), () => stop.abort());
}

export const api = {
  getMeta: () => requestJson<MetaResponse>("/api/v1/meta"),
  getMe: () => requestJson<{ authenticated: boolean; student: StudentProfile | null }>("/api/v1/me"),
  quickStart: (payload: {
    nickname: string;
    department: string;
    second_department?: string;
    enrollment?: Enrollment;
    grade: number;
    purposes?: string[];
    agreed_terms: string;
  }) => requestJson<{ student: StudentProfile }>("/api/v1/auth/quick-start", { method: "POST", body: JSON.stringify(payload) }),
  updateProfile: (payload: {
    nickname?: string;
    department?: string;
    second_department?: string;
    enrollment?: Enrollment;
    grade?: number;
    purposes?: string[];
  }) => requestJson<{ student: StudentProfile }>("/api/v1/me/profile", { method: "PUT", body: JSON.stringify(payload) }),
  deleteAccount: () => requestJson<{ deleted: boolean }>("/api/v1/me", { method: "DELETE" }),
  joinWithKakao: (version: string) =>
    requestJson<{ student: StudentProfile }>("/api/v1/auth/kakao/join", { method: "POST", body: JSON.stringify({ agreed_terms: version }) }),
  cancelKakaoJoin: () => requestJson<{ ok: boolean }>("/api/v1/auth/kakao/join", { method: "DELETE" }),
  agreeTerms: (version: string) =>
    requestJson<{ student: StudentProfile }>("/api/v1/me/terms", { method: "PUT", body: JSON.stringify({ agreed_terms: version }) }),
  logout: () => requestJson<{ ok: boolean }>("/api/v1/auth/logout", { method: "POST" }),
  getNotices: (params: {
    purpose?: string;
    q?: string;
    sort?: NoticeSort;
    include_closed?: boolean;
    scope?: NoticeScope;
    /** scope가 dept면 학과, college면 단과대학 이름. 비우면 내 학과와 복수전공 */
    department?: string;
    /** 참이면 검색어를 고치지 않고 친 그대로 찾는다 */
    exact?: boolean;
  }) => {
    const sp = new URLSearchParams();
    if (params.scope && params.scope !== "all") sp.set("scope", params.scope);
    if (params.department) sp.set("department", params.department);
    if (params.exact) sp.set("exact", "true");
    if (params.purpose) sp.set("purpose", params.purpose);
    if (params.q) sp.set("q", params.q);
    if (params.sort) sp.set("sort", params.sort);
    if (params.include_closed) sp.set("include_closed", "true");
    return requestJson<FeedResponse>(`/api/v1/notices?${sp.toString()}`);
  },
  getNoticeSources: () => requestJson<NoticeSourcesResponse>("/api/v1/notices/sources"),
  suggest: (q: string, signal?: AbortSignal, kinds: SuggestKind[] = []) =>
    requestJson<SuggestResponse>(
      `/api/v1/search/suggest?${new URLSearchParams({ q, ...(kinds.length ? { kinds: kinds.join(",") } : {}) }).toString()}`,
      { signal },
    ),
  getNoticeDetail: (id: string) => requestJson<NoticeDetail>(`/api/v1/notices/${encodeURIComponent(id)}`),
  getRelated: (id: string) =>
    requestJson<RelatedNoticesResponse>(`/api/v1/notices/${encodeURIComponent(id)}/related`),
  getUpcomingNotices: () => requestJson<UpcomingNoticesResponse>("/api/v1/notices/upcoming"),
  getUpcomingWatches: () => requestJson<UpcomingWatchesResponse>("/api/v1/upcoming/watches"),
  watchUpcoming: (id: string) =>
    requestJson<UpcomingWatchesResponse>(`/api/v1/upcoming/watches/${encodeURIComponent(id)}`, {
      method: "PUT",
    }),
  unwatchUpcoming: (id: string) =>
    requestJson<UpcomingWatchesResponse>(`/api/v1/upcoming/watches/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  getPastNotices: (q: string, page = 1, exact = false) =>
    requestJson<PastNoticesResponse>(
      `/api/v1/notices/past?${new URLSearchParams({ q, page: String(page), ...(exact ? { exact: "true" } : {}) }).toString()}`,
    ),
  getPastNoticesOf: (scope: NoticeScope, department: string, page = 1) =>
    requestJson<PastNoticesResponse>(
      `/api/v1/notices/past?${new URLSearchParams({ scope, page: String(page), ...(department ? { department } : {}) }).toString()}`,
    ),
  getAnswer: (q: string, exact = false) =>
    requestJson<AnswerResponse>(
      `/api/v1/answers?${new URLSearchParams({ q, ...(exact ? { exact: "true" } : {}) }).toString()}`,
    ),
  getQuestionsOverview: () => requestJson<QuestionOverviewResponse>("/api/v1/questions"),
  searchQuestions: (q: string, exact = false) =>
    requestJson<QuestionSearchResponse>(
      `/api/v1/questions?${new URLSearchParams({ q, ...(exact ? { exact: "true" } : {}) }).toString()}`,
    ),
  getQuestionDetail: (id: string) =>
    requestJson<QuestionDetail>(`/api/v1/questions/${encodeURIComponent(id)}`),
  getBookmarks: () => requestJson<{ items: BookmarkRecord[] }>("/api/v1/bookmarks"),
  /**
   * `deadlines`가 없으면 찜만 한다(이미 등록한 것은 그대로). 빈 목록이면 모두 해제하고 찜은 남긴다.
   * 배포 전 화면이 찜만 할 때도 빈 목록을 보냈으므로, 모두 해제하라는 뜻은 `clear`로 따로 알린다.
   */
  addBookmark: (payload: { notice_id: string; deadlines?: PickedDeadline[] }) =>
    requestJson<{ bookmark: SavedRecord; before: StoredRecord | null }>("/api/v1/bookmarks", {
      method: "POST",
      body: JSON.stringify(payload.deadlines?.length === 0 ? { ...payload, clear: true } : payload),
      keepalive: true, // 누르자마자 화면을 떠나도 끝까지 보낸다
    }),
  removeBookmark: (noticeId: string) =>
    requestJson<{ removed: boolean; bookmark: StoredRecord | null }>(`/api/v1/bookmarks/${encodeURIComponent(noticeId)}`, {
      method: "DELETE",
      keepalive: true,
    }),
  /** 뺐던 찜을 되돌릴 때만 쓴다. 마감을 모르던 공지에 적어 둔 신청한 때다. */
  restoreApplied: (noticeId: string, at: string) =>
    requestJson<unknown>(`/api/v1/bookmarks/${encodeURIComponent(noticeId)}/applied`, {
      method: "PUT",
      body: JSON.stringify({ applied: true, at }),
    }),
  getTerm: () => requestJson<TermView>("/api/v1/term"),
  /** `신청 안 함`. 이 일에 등록한 마감만 풀고 찜은 남긴다. `step`이 있으면 그 마감 하나만이다. */
  giveUpTask: (key: string, step = "") =>
    requestJson<TermView>("/api/v1/term/give-up", { method: "PUT", body: JSON.stringify({ key, step }) }),
  markTermStep: (payload: { key: string; step: string; done: boolean; at?: string }) =>
    requestJson<TermView>("/api/v1/term/steps", { method: "PUT", body: JSON.stringify(payload) }),
  getCalendar: () => requestJson<CalendarResponse>("/api/v1/calendar"),
  getPushKey: () => requestJson<{ public_key: string }>("/api/v1/push/key"),
  getPushStatus: (endpoint: string) =>
    requestJson<{ on: boolean }>("/api/v1/push/status", { method: "POST", body: JSON.stringify({ endpoint }) }),
  turnPushOn: (device: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
    requestJson<{ on: boolean }>("/api/v1/push/subscription", { method: "PUT", body: JSON.stringify(device) }),
  turnPushOff: (endpoint: string) =>
    requestJson<{ on: boolean }>("/api/v1/push/subscription", { method: "DELETE", body: JSON.stringify({ endpoint }) }),
  sendReport: (payload: { notice_id: string; kind: ReportKind; detail: string }) =>
    requestJson<{ received: boolean }>("/api/v1/reports", { method: "POST", body: JSON.stringify(payload) }),
  getMeals: (week = "") => requestJson<MealsResponse>(`/api/v1/meals${week ? `?week=${week}` : ""}`),
};
