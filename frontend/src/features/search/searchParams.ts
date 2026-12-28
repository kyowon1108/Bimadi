import type { NoticeScope } from "@/shared/api/types";
import {
  type NoticeSort,
  parsePageParam,
  parsePurposeParam,
  parseScopeParam,
  parseSortParam,
  SEARCH_MAX_LENGTH,
} from "@/shared/lib/noticeParams";
import { withQuery } from "@/shared/lib/withQuery";

export type SearchTab = "notice" | "ask" | "past";
export type SearchNoticeSort = NoticeSort;

export { SEARCH_MAX_LENGTH };

export const RECOMMENDED_SEARCHES = [
  "국가장학금",
  "복학",
  "다전공",
  "재수강",
  "국가근로",
  "계절학기",
  "기숙사",
  "교환학생",
] as const;

export const POPULAR_EMPTY_SEARCHES = [
  "국가장학금",
  "복학",
  "다전공",
  "계절학기",
] as const;

export function parseSearchPurpose(raw: string | null): string {
  return parsePurposeParam(raw);
}

export function parseSearchScope(raw: string | null): NoticeScope {
  return parseScopeParam(raw);
}

export function parseSearchExact(raw: string | null): boolean {
  return raw === "1" || raw === "true";
}

export function parseSearchPage(raw: string | null): number {
  return parsePageParam(raw);
}

export function parseSearchSort(raw: string | null): SearchNoticeSort {
  return parseSortParam(raw, true);
}

export function hasNoticeFilterParams(params: URLSearchParams): boolean {
  const purpose = params.get("purpose");
  const scope = params.get("scope");
  const sort = params.get("sort");
  const view = params.get("view");
  return Boolean(
    (purpose && purpose !== "all") ||
      (scope && scope !== "all") ||
      (sort && (sort === "match" || sort === "deadline" || sort === "recent")) ||
      view === "upcoming",
  );
}

/** 주소에 명시된 탭. 없으면 null을 돌려주어 결과에 따라 첫 탭을 고르게 한다. */
export function parseExplicitSearchTab(params: URLSearchParams): SearchTab | null {
  const raw = params.get("tab");
  if (raw === "notice" || raw === "ask" || raw === "past") return raw;
  if (raw === "guide") return "ask";
  if (!raw && hasNoticeFilterParams(params)) return "notice";
  return null;
}

/**
 * 처음 열리는 탭(B2 규약):
 * 찾은 말이 제목에 든 공지가 있으면 `공지`, 없고 질문이 있으면 `질문`, 둘 다 없으면 `과거 공지`.
 * 세 기준 모두 비었으나 조건 일치나 예정 공지만 있으면 `공지`를 연다.
 */
export function defaultSearchTab(summary: {
  has_title_notice: boolean;
  counts: { notice: number; upcoming: number; ask: number; situations: number; past: number };
}): SearchTab {
  if (summary.has_title_notice) return "notice";
  if (summary.counts.ask > 0 || summary.counts.situations > 0) return "ask";
  if (summary.counts.past > 0) return "past";
  if (summary.counts.notice > 0 || summary.counts.upcoming > 0) return "notice";
  return "notice";
}

/** 세 탭(공지, 질문, 과거 공지)에 적을 수와 전체 건수. 공지 탭 수는 예정 공지까지 합쳐 실제 줄 수와 맞춘다. */
export function searchTabCounts(counts?: {
  notice: number;
  upcoming: number;
  ask: number;
  situations: number;
  past: number;
}): { notice: number; ask: number; past: number; total: number } {
  if (!counts) return { notice: 0, ask: 0, past: 0, total: 0 };
  return {
    notice: counts.notice + counts.upcoming,
    ask: counts.ask + Math.min(counts.situations, 2),
    past: counts.past,
    total: counts.notice + counts.upcoming + counts.ask + counts.situations + counts.past,
  };
}

export function buildSearchHref(opts: {
  q: string;
  /** 직접 고른 탭이면 주소에 남기고, 첫 검색처럼 아직 고르지 않았으면 null/생략한다. */
  tab?: SearchTab | null;
  exact?: boolean;
  purpose?: string;
  scope?: NoticeScope;
  department?: string;
  sort?: SearchNoticeSort;
  upcoming?: boolean;
  page?: number;
  open?: string | null;
}): string {
  const q = opts.q.trim().slice(0, SEARCH_MAX_LENGTH);
  if (!q) return "/search/";

  const next = new URLSearchParams();
  next.set("q", q);
  if (opts.exact) next.set("exact", "1");
  if (opts.tab) next.set("tab", opts.tab);

  if (opts.tab === "notice") {
    const purpose = opts.purpose ?? "all";
    const scope = opts.scope ?? "all";
    const department = (opts.department ?? "").trim();
    const sort = opts.sort ?? "match";
    if (purpose !== "all") next.set("purpose", purpose);
    if (scope !== "all") {
      next.set("scope", scope);
      if ((scope === "dept" || scope === "college") && department) {
        next.set("department", department);
      }
    }
    if (opts.upcoming) {
      next.set("view", "upcoming");
    } else if (sort !== "match") {
      next.set("sort", sort);
    }
    if (opts.page && opts.page > 1) next.set("page", String(opts.page));
  } else if (opts.tab === "past") {
    if (opts.page && opts.page > 1) next.set("page", String(opts.page));
  }

  if (opts.open) next.set("open", opts.open);
  return withQuery("/search/", next);
}

/** 옛 주소(`/list/?q=…`, `/ask/?q=…`, `/list/?focus=search`)를 `/search/` 주소로 바꾼다. */
export function movedSearchHref(pathname: string, params: URLSearchParams): string | null {
  const clean = pathname.replace(/\/+$/, "") || "/";
  if (clean !== "/list" && clean !== "/ask") return null;
  if (params.has("stay") || params.get("kakao") === "terms") return null;

  const q = (params.get("q") ?? "").trim();
  if (!q) {
    return params.get("focus") === "search" ? "/search/" : null;
  }

  const exact = parseSearchExact(params.get("exact"));
  const rawTab = (params.get("tab") ?? "").trim();
  if (clean === "/ask") {
    let tab: SearchTab | null = null;
    if (rawTab === "ask" || rawTab === "guide") tab = "ask";
    else if (rawTab === "past" || rawTab === "notice") tab = rawTab;
    return buildSearchHref({ q, exact, tab });
  }

  const purpose = (params.get("purpose") ?? "").trim();
  const scope = parseSearchScope(params.get("scope"));
  const department = (params.get("department") ?? "").trim();
  const rawSort = (params.get("sort") ?? "").trim();
  const upcoming = params.get("view") === "upcoming";
  const page = parseSearchPage(params.get("page"));
  const open = (params.get("open") ?? "").trim() || null;

  const hasNoticeFilters = Boolean(
    (purpose && purpose !== "all") ||
      scope !== "all" ||
      upcoming ||
      rawSort === "match" ||
      rawSort === "deadline" ||
      rawSort === "recent",
  );

  let tab: SearchTab | null = null;
  if (rawTab === "ask" || rawTab === "guide") tab = "ask";
  else if (rawTab === "past") tab = "past";
  else if (rawTab === "notice" || hasNoticeFilters) tab = "notice";

  return buildSearchHref({
    q,
    tab,
    exact,
    purpose: tab === "notice" ? purpose || "all" : undefined,
    scope: tab === "notice" ? scope : undefined,
    department: tab === "notice" ? department : undefined,
    sort:
      tab === "notice" && (rawSort === "match" || rawSort === "deadline" || rawSort === "recent")
        ? rawSort
        : undefined,
    upcoming: tab === "notice" ? upcoming : undefined,
    page,
    open,
  });
}
