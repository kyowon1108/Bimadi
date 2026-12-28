"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { buildSearchHref, movedSearchHref } from "@/features/search/searchParams";
import type { NoticeScope } from "@/shared/api/types";
import { parsePurposeParam } from "@/shared/lib/noticeParams";
import {
  applyScopeToParams,
  buildListHref,
  type ListSort,
  parsePageParam,
  parseScopeParam,
  parseSortParam,
} from "./listParams";

/**
 * 공지 훑어보기(`/list/`)의 분류, 올린 곳, 정렬, 예정 공지 상태를 다룬다.
 * 옛 찾기 주소(`/list/?q=…`, `/list/?focus=search`)는 즉시 `/search/`로 보낸다.
 */
export function useListSearch() {
  const router = useRouter();
  const params = useSearchParams();
  const paramsString = params.toString();

  const redirectTarget = movedSearchHref("/list/", params);

  const purpose = parsePurposeParam(params.get("purpose"));
  const scope = parseScopeParam(params.get("scope"));
  const scopeDepartment =
    scope === "dept" || scope === "college" ? (params.get("department") ?? "").trim() : "";
  const isUpcoming = params.get("view") === "upcoming";
  const requestedPage = parsePageParam(params.get("page"));
  const sort = parseSortParam(params.get("sort"), false);

  const [searchInput, setSearchInput] = useState("");
  const latestParamsRef = useRef(paramsString);
  const detachHistoryRef = useRef<(() => void) | null>(null);
  latestParamsRef.current = paramsString;

  useEffect(() => {
    if (!redirectTarget) return;
    router.replace(redirectTarget);
  }, [redirectTarget, router]);

  const updateUrl = useCallback(
    (mutate: (next: URLSearchParams) => void) => {
      const next = new URLSearchParams(latestParamsRef.current);
      mutate(next);
      next.delete("q");
      next.delete("tab");
      next.delete("exact");
      next.delete("focus");
      const nextStr = next.toString();
      latestParamsRef.current = nextStr;
      detachHistoryRef.current?.();
      // router.replace는 받아 온 화면을 가끔 적용하지 않아 누른 분류가 씹힌다. 조건만 바뀌니 주소만 바꾼다
      window.history.replaceState(null, "", `/list/${nextStr ? `?${nextStr}` : ""}`);
    },
    [],
  );

  const submitSearch = useCallback(
    (rawTerm: string) => {
      const trimmed = rawTerm.trim();
      if (!trimmed) return;
      router.push(buildSearchHref({ q: trimmed }));
    },
    [router],
  );

  const setScopeFilter = useCallback(
    (nextScope: NoticeScope, nextDepartment: string) => {
      updateUrl((next) => {
        applyScopeToParams(next, nextScope, nextDepartment);
        next.delete("page");
      });
    },
    [updateUrl],
  );

  const setPurpose = useCallback(
    (nextPurpose: string) => {
      updateUrl((next) => {
        if (nextPurpose === "all") next.delete("purpose");
        else next.set("purpose", nextPurpose);
        next.delete("page");
      });
    },
    [updateUrl],
  );

  const toggleUpcoming = useCallback(() => {
    updateUrl((next) => {
      if (next.get("view") === "upcoming") {
        next.delete("view");
      } else {
        next.set("view", "upcoming");
        next.delete("sort");
      }
      next.delete("page");
    });
  }, [updateUrl]);

  const setSort = useCallback(
    (nextSort: ListSort) => {
      updateUrl((next) => {
        next.delete("view");
        if (nextSort === "deadline") next.delete("sort");
        else next.set("sort", nextSort);
        next.delete("page");
      });
    },
    [updateUrl],
  );

  const hrefForPage = useCallback(
    (targetPage: number) =>
      buildListHref({
        purpose,
        sort,
        scope,
        department: scopeDepartment,
        upcoming: isUpcoming,
        page: targetPage,
      }),
    [isUpcoming, purpose, scope, scopeDepartment, sort],
  );

  return {
    redirecting: Boolean(redirectTarget),
    purpose,
    isUpcoming,
    scope,
    scopeDepartment,
    requestedPage,
    sort,
    searchInput,
    setSearchInput,
    detachHistoryRef,
    submitSearch,
    setScopeFilter,
    setPurpose,
    toggleUpcoming,
    setSort,
    hrefForPage,
  };
}
