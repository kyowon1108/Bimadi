import { byDeadline, byPosted } from "@/features/notices/groupNotices";
import type {
  NoticeScope,
  NoticeSourcesResponse,
  NoticeSummary,
  StudentProfile,
  UpcomingNoticeItem,
} from "@/shared/api/types";
import { isClosedOnDate, isDatedOpenNotice, isPendingNotice } from "./dateGroups";
import {
  type NoticeSort,
  parsePageParam,
  parseScopeParam,
  parseSortParam,
} from "@/shared/lib/noticeParams";
import { withQuery } from "@/shared/lib/withQuery";

export type ListSort = NoticeSort;
export { parsePageParam, parseScopeParam, parseSortParam };

/**
 * 목록 정렬. 검색 중 정확도순(match)이면 서버가 준 순서를 그대로 유지한다.
 * 마감순은 열린 마감 -> 마감 확인 중(pending) -> 마감 없음 -> 마감 지남(맨 뒤) 규칙을 따른다.
 */
export function orderListNotices(
  items: NoticeSummary[],
  sort: ListSort,
  isSearching: boolean,
  today?: string,
): NoticeSummary[] {
  if (sort === "match") return items;

  const deptFirst = (a: { from_my_department: boolean }, b: { from_my_department: boolean }) =>
    isSearching ? Number(Boolean(b.from_my_department)) - Number(Boolean(a.from_my_department)) : 0;

  const closed = items
    .filter((n) => isClosedOnDate(n, today))
    .sort((a, b) => deptFirst(a, b) || byPosted(a, b));

  if (sort === "recent") {
    const open = items
      .filter((n) => !isClosedOnDate(n, today))
      .sort((a, b) => deptFirst(a, b) || byPosted(a, b));
    return [...open, ...closed];
  }

  const dated = items
    .filter((n) => isDatedOpenNotice(n, today))
    .sort((a, b) => deptFirst(a, b) || byDeadline(a, b));
  const pending = items
    .filter((n) => !isClosedOnDate(n, today) && isPendingNotice(n))
    .sort((a, b) => deptFirst(a, b) || byPosted(a, b));
  const undated = items
    .filter((n) => !isClosedOnDate(n, today) && !isPendingNotice(n) && !isDatedOpenNotice(n, today))
    .sort((a, b) => deptFirst(a, b) || byPosted(a, b));
  return [...dated, ...pending, ...undated, ...closed];
}

/** api.getNoticeSources() 응답을 DepartmentList가 쓸 단과대 맵과 개수 맵(0건 제외)으로 바꾼다. */
export function buildSourceMaps(sources: NoticeSourcesResponse | undefined): {
  colleges: Record<string, string[]>;
  counts: Record<string, number>;
} {
  const colleges: Record<string, string[]> = {};
  const counts: Record<string, number> = {};
  for (const group of sources?.colleges ?? []) {
    const depts = group.departments ?? [];
    colleges[group.college] = depts.map((d) => d.name);
    if (group.total > 0) counts[group.college] = group.total;
    for (const d of depts) {
      if (d.total > 0) counts[d.name] = d.total;
    }
  }
  return { colleges, counts };
}

export function upcomingMatchesFilters(
  item: UpcomingNoticeItem,
  opts: {
    purpose: string;
    scope: NoticeScope;
    department: string;
    student?: StudentProfile | null;
    colleges?: Record<string, string[]>;
  },
): boolean {
  if (opts.purpose !== "all" && item.purpose !== opts.purpose) {
    return false;
  }
  if (opts.scope === "all") return true;

  const colleges = opts.colleges ?? {};
  const collegeOf: Record<string, string> = {};
  for (const [col, depts] of Object.entries(colleges)) {
    for (const d of depts) collegeOf[d] = col;
  }
  const itemCollege =
    item.department in colleges ? item.department : (collegeOf[item.department] ?? "");

  if (opts.scope === "hq") return !itemCollege;
  if (opts.scope === "college") {
    const targets = opts.department
      ? [opts.department]
      : [opts.student?.college ?? "", opts.student?.second_college ?? ""].filter(Boolean);
    return targets.length === 0 || targets.includes(itemCollege);
  }
  const targets = opts.department
    ? [opts.department]
    : [opts.student?.department ?? "", opts.student?.second_department ?? ""].filter(Boolean);
  return (
    targets.length === 0 ||
    targets.some((t) => (t in colleges ? itemCollege === t : item.department === t))
  );
}

export function buildListHref(opts: {
  purpose: string;
  sort: ListSort;
  scope: NoticeScope;
  department: string;
  upcoming?: boolean;
  page?: number;
}): string {
  const next = new URLSearchParams();

  if (opts.scope !== "all") next.set("scope", opts.scope);
  if ((opts.scope === "dept" || opts.scope === "college") && opts.department) {
    next.set("department", opts.department);
  }
  if (opts.purpose !== "all") next.set("purpose", opts.purpose);
  if (opts.upcoming) {
    next.set("view", "upcoming");
  } else if (opts.sort !== "deadline") {
    next.set("sort", opts.sort);
  }
  if (opts.page && opts.page > 1) next.set("page", String(opts.page));

  return withQuery("/list/", next);
}

/** 올린 곳(scope, department)을 URLSearchParams에 반영한다. */
export function applyScopeToParams(
  next: URLSearchParams,
  nextScope: NoticeScope,
  nextDepartment: string,
): void {
  if (nextScope === "all") {
    next.delete("scope");
    next.delete("department");
  } else {
    next.set("scope", nextScope);
    if ((nextScope === "dept" || nextScope === "college") && nextDepartment) {
      next.set("department", nextDepartment);
    } else {
      next.delete("department");
    }
  }
}
