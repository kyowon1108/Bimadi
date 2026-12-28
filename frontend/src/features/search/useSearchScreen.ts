"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import type { NoticeScope } from "@/shared/api/types";
import { currentParams, pushAddress, replaceAddress } from "@/shared/lib/addressOnly";
import {
  buildSearchHref,
  parseExplicitSearchTab,
  parseSearchExact,
  parseSearchPage,
  parseSearchPurpose,
  parseSearchScope,
  parseSearchSort,
  SEARCH_MAX_LENGTH,
  type SearchNoticeSort,
  type SearchTab,
} from "./searchParams";

function readAddress(params: URLSearchParams) {
  const scope = parseSearchScope(params.get("scope"));
  return {
    q: (params.get("q") ?? "").trim(),
    exact: parseSearchExact(params.get("exact")),
    tab: parseExplicitSearchTab(params),
    purpose: parseSearchPurpose(params.get("purpose")),
    scope,
    department:
      scope === "dept" || scope === "college" ? (params.get("department") ?? "").trim() : "",
    upcoming: params.get("view") === "upcoming",
    sort: parseSearchSort(params.get("sort")),
    page: parseSearchPage(params.get("page")),
  };
}

/**
 * `/search/` 주소와 입력칸, 히스토리 규칙을 한곳에서 다룬다.
 * - 빈 `/search/`에서 첫 검색어를 넣으면 replace해 뒤로 한 번에 찾기 전 화면으로 돌아가게 한다.
 * - 이미 검색어 결과가 있는 상태에서 새 검색어를 넣으면 push해 방문 기록에 쌓는다.
 * - 탭, 거르기, 정렬, exact 전환은 모두 replace로 주소만 갈아 끼운다. 쪽 번호는 push한다.
 */
export function useSearchScreen() {
  const {
    q: qParam,
    exact,
    tab: explicitTab,
    purpose,
    scope,
    department,
    upcoming: isUpcomingView,
    sort,
    page,
  } = readAddress(useSearchParams());

  const [input, setInput] = useState(qParam);
  const detachHistoryRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    setInput(qParam);
  }, [qParam]);

  const submitQuery = useCallback(
    (raw: string) => {
      const trimmed = raw.trim().slice(0, SEARCH_MAX_LENGTH);
      if (!trimmed) return;
      setInput(trimmed);
      detachHistoryRef.current?.();
      const href = buildSearchHref({ q: trimmed });
      if (!qParam) {
        replaceAddress(href);
      } else if (trimmed !== qParam || exact) {
        pushAddress(href);
        window.scrollTo({ top: 0, behavior: "auto" });
      }
    },
    [exact, qParam],
  );

  const replaceWith = useCallback(
    (next: {
      tab?: SearchTab | null;
      exact?: boolean;
      purpose?: string;
      scope?: NoticeScope;
      department?: string;
      sort?: SearchNoticeSort;
      upcoming?: boolean;
      page?: number;
    }) => {
      const now = readAddress(currentParams());
      if (!now.q) return;
      detachHistoryRef.current?.();
      replaceAddress(buildSearchHref({ ...now, page: 1, ...next }));
    },
    [],
  );

  const hrefForTab = useCallback(
    (tab: SearchTab) =>
      buildSearchHref({
        q: qParam,
        tab,
        exact,
        purpose: tab === "notice" ? purpose : undefined,
        scope: tab === "notice" ? scope : undefined,
        department: tab === "notice" ? department : undefined,
        sort: tab === "notice" ? sort : undefined,
        upcoming: tab === "notice" ? isUpcomingView : undefined,
      }),
    [department, exact, isUpcomingView, purpose, qParam, scope, sort],
  );

  const hrefForPage = useCallback(
    (activeTab: SearchTab, targetPage: number) =>
      buildSearchHref({
        q: qParam,
        tab: activeTab,
        exact,
        purpose,
        scope,
        department,
        sort,
        upcoming: isUpcomingView,
        page: targetPage,
      }),
    [department, exact, isUpcomingView, purpose, qParam, scope, sort],
  );

  return {
    q: qParam,
    exact,
    explicitTab,
    purpose,
    scope,
    department,
    isUpcomingView,
    sort,
    page,
    input,
    setInput,
    detachHistoryRef,
    submitQuery,
    enableExact: () => replaceWith({ exact: true, page: 1 }),
    setPurpose: (nextPurpose: string) => replaceWith({ tab: "notice", purpose: nextPurpose, page: 1 }),
    setScope: (nextScope: NoticeScope, nextDepartment: string) =>
      replaceWith({ tab: "notice", scope: nextScope, department: nextDepartment, page: 1 }),
    setSort: (nextSort: SearchNoticeSort) =>
      replaceWith({ tab: "notice", sort: nextSort, upcoming: false, page: 1 }),
    toggleUpcoming: () =>
      replaceWith({ tab: "notice", upcoming: !readAddress(currentParams()).upcoming, page: 1 }),
    hrefForTab,
    hrefForPage,
  };
}
