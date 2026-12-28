import { ApiError } from "@/shared/api/client";
import type {
  FeedResponse,
  GuidePeriod,
  NoticeScope,
  NoticeSummary,
  PastNoticeItem,
  PastNoticesResponse,
  QuestionRow,
  UpcomingNoticeItem,
} from "@/shared/api/types";
import type { SearchNoticeSort } from "./searchParams";

export interface SearchSituationItem {
  theme: string;
  theme_title: string;
  id: string;
  tab: string;
  label: string;
  mascot: string;
  when: GuidePeriod | null;
  big: string;
  small: string;
}

export interface SearchQuestionItem extends QuestionRow {
  /** 한 줄 요약 답. 확인이 필요한 답이면 빈 글자다. */
  short?: string;
}

export interface UnifiedSearchCounts {
  notice: number;
  upcoming: number;
  ask: number;
  situations: number;
  past: number;
}

export interface UnifiedSearchResponse {
  query: string;
  corrected: string;
  in_conditions_only: boolean;
  has_title_notice: boolean;
  situations: SearchSituationItem[];
  notices: NoticeSummary[];
  /** 찾은 말이 본문에만 있는 공지. 어떤 정렬에서든 뒤에 둔다. */
  passing_ids?: string[];
  upcoming: UpcomingNoticeItem[];
  questions: SearchQuestionItem[];
  past: {
    items: PastNoticeItem[];
    total: number;
    page: number;
    pages: number;
  };
  counts: UnifiedSearchCounts;
}

const READ_TIMEOUT_MS = 15_000;

async function fetchJsonWithSignal<T>(url: string, outerSignal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  if (outerSignal) {
    if (outerSignal.aborted) controller.abort();
    else outerSignal.addEventListener("abort", onAbort, { once: true });
  }
  const timer = window.setTimeout(() => controller.abort(), READ_TIMEOUT_MS);
  try {
    const res = await fetch(url, {
      credentials: "include",
      signal: controller.signal,
      headers: { "Content-Type": "application/json" },
    });
    if (!res.ok) {
      let msg = `요청 실패 (HTTP ${res.status})`;
      try {
        const body = await res.json();
        if (body?.detail) msg = String(body.detail);
      } catch {
        // JSON이 아닌 오류 응답은 상태 코드만 알린다
      }
      throw new ApiError(msg, res.status);
    }
    return (await res.json()) as T;
  } finally {
    window.clearTimeout(timer);
    outerSignal?.removeEventListener("abort", onAbort);
  }
}

export const searchApi = {
  searchAll: (q: string, exact = false, signal?: AbortSignal) => {
    const sp = new URLSearchParams({ q });
    if (exact) sp.set("exact", "true");
    return fetchJsonWithSignal<UnifiedSearchResponse>(`/api/v1/search?${sp.toString()}`, signal);
  },
  searchNotices: (
    params: {
      q: string;
      exact?: boolean;
      purpose?: string;
      scope?: NoticeScope;
      department?: string;
      sort?: SearchNoticeSort;
    },
    signal?: AbortSignal,
  ) => {
    const sp = new URLSearchParams();
    if (params.scope && params.scope !== "all") sp.set("scope", params.scope);
    if (params.department) sp.set("department", params.department);
    if (params.exact) sp.set("exact", "true");
    if (params.purpose) sp.set("purpose", params.purpose);
    if (params.q) sp.set("q", params.q);
    if (params.sort) sp.set("sort", params.sort);
    sp.set("include_closed", "true");
    return fetchJsonWithSignal<FeedResponse>(`/api/v1/notices?${sp.toString()}`, signal);
  },
  searchPast: (q: string, page = 1, exact = false, signal?: AbortSignal) => {
    const sp = new URLSearchParams({ q, page: String(page) });
    if (exact) sp.set("exact", "true");
    return fetchJsonWithSignal<PastNoticesResponse>(
      `/api/v1/notices/past?${sp.toString()}`,
      signal,
    );
  },
};
