"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { buildSourceMaps, upcomingMatchesFilters } from "@/app/list/listParams";
import { api } from "@/shared/api/client";
import type { NoticeScope } from "@/shared/api/types";
import { searchApi } from "./searchApi";
import { defaultSearchTab, type SearchTab, searchTabCounts } from "./searchParams";

/** 찾기 화면의 서버 조회와 현재 탭, 탭별 개수를 한데 묶는다. */
export function useSearchData(opts: {
  q: string;
  exact: boolean;
  explicitTab: SearchTab | null;
  purpose: string;
  scope: NoticeScope;
  department: string;
  isUpcomingView: boolean;
  page: number;
}) {
  const { q, exact, explicitTab, purpose, scope, department, isUpcomingView, page } = opts;

  const { data: me, isSuccess: meReady } = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const sourcesRes = useQuery({
    queryKey: ["notices", "sources"],
    queryFn: api.getNoticeSources,
    enabled: Boolean(q),
    retry: false,
    staleTime: 60_000,
  });
  const { colleges: sourceColleges } = useMemo(
    () => buildSourceMaps(sourcesRes.data),
    [sourcesRes.data],
  );

  // 응답이 늦어도 앞 검색어의 결과를 placeholderData로 남기지 않는다.
  const unified = useQuery({
    queryKey: ["search", "all", q, exact],
    queryFn: ({ signal }) => searchApi.searchAll(q, exact, signal),
    enabled: Boolean(q),
    retry: false,
  });
  const data = unified.data?.query === q ? unified.data : undefined;

  const activeTab: SearchTab = useMemo(() => {
    if (explicitTab) return explicitTab;
    return data ? defaultSearchTab(data) : "notice";
  }, [data, explicitTab]);

  const needsCustomNotices =
    Boolean(q) &&
    activeTab === "notice" &&
    !isUpcomingView &&
    (purpose !== "all" || scope !== "all");

  const filteredFeed = useQuery({
    queryKey: ["search", "notices", q, exact, purpose, scope, department],
    queryFn: ({ signal }) =>
      searchApi.searchNotices(
        {
          q,
          exact: exact || undefined,
          purpose,
          scope,
          department: department || undefined,
          sort: "match",
        },
        signal,
      ),
    enabled: needsCustomNotices,
    retry: false,
  });

  const canSearchPast = q.slice(0, 60).trim().length >= 2;
  const needsPastPage = Boolean(q) && activeTab === "past" && canSearchPast && page > 1;
  const pastPageRes = useQuery({
    queryKey: ["search", "past", q, exact, page],
    queryFn: ({ signal }) => searchApi.searchPast(q.slice(0, 60).trim(), page, exact, signal),
    enabled: needsPastPage,
    retry: false,
  });

  const activeNotices = useMemo(() => {
    if (!q) return [];
    return needsCustomNotices ? (filteredFeed.data?.items ?? []) : (data?.notices ?? []);
  }, [data?.notices, filteredFeed.data?.items, needsCustomNotices, q]);

  const filteredUpcoming = useMemo(
    () =>
      (data?.upcoming ?? []).filter((item) =>
        upcomingMatchesFilters(item, {
          purpose,
          scope,
          department,
          student: me?.student ?? null,
          colleges: sourceColleges,
        }),
      ),
    [data?.upcoming, department, me?.student, purpose, scope, sourceColleges],
  );

  const tabCounts = useMemo(() => {
    const base = searchTabCounts(data?.counts);
    if (!data) return base;
    if (isUpcomingView) return { ...base, notice: filteredUpcoming.length };
    if (needsCustomNotices && filteredFeed.data) {
      return { ...base, notice: filteredFeed.data.items.length + filteredUpcoming.length };
    }
    return base;
  }, [data, filteredFeed.data, filteredUpcoming.length, isUpcomingView, needsCustomNotices]);

  const hasMyDepartment = Boolean(
    me?.student?.department.trim() || me?.student?.second_department.trim(),
  );
  const needsDepartment =
    (scope === "dept" || scope === "college") && !department && meReady && !hasMyDepartment;

  return {
    me,
    sources: sourcesRes.data,
    sourceColleges,
    unified,
    data,
    activeTab,
    activeNotices,
    filteredUpcoming,
    needsCustomNotices,
    filteredFeed,
    canSearchPast,
    needsPastPage,
    pastPageRes,
    needsDepartment,
    tabCounts,
  };
}
