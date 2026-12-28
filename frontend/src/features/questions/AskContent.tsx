"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { SearchBox } from "@/features/search/SearchBox";
import { StaticSearchBox } from "@/features/search/StaticSearchBox";
import { AskedQuestionsSection } from "@/features/themes/home/AskedQuestionsSection";
import {
  buildGuideThemeRows,
  GUIDE_SEARCH_HINT,
  guideSearchHref,
  selectAskedQuestions,
  selectHomeLeads,
} from "@/features/themes/home/guideHomeModel";
import {
  GuideThemeList,
  GuideThemeListSkeleton,
} from "@/features/themes/home/GuideThemeList";
import { NowLeadsSection } from "@/features/themes/home/NowLeadsSection";
import { themeApi } from "@/features/themes/themeApi";
import type { SuggestItem } from "@/shared/api/types";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { Skeleton, SkeletonGroup } from "@/shared/ui/Skeleton";
import { questionHref } from "./questionLinks";

const STACK = "flex w-full flex-col gap-4";

function GuideOverviewSkeleton() {
  return (
    <SkeletonGroup label="가이드 불러오는 중" className={STACK}>
      <div>
        <Skeleton className="h-[144px] w-full !rounded-[12px] md:h-[172px]" />
        <Skeleton className="mt-1 h-11 w-full !rounded-[8px]" />
      </div>
      <GuideThemeListSkeleton />
    </SkeletonGroup>
  );
}

function AskPageFallback() {
  return (
    <>
      <StaticSearchBox placeholder={GUIDE_SEARCH_HINT} />
      <GuideOverviewSkeleton />
    </>
  );
}

function AskContentInner() {
  const router = useRouter();
  const params = useSearchParams();

  const qParam = (params.get("q") ?? "").trim();
  const exactParam = params.get("exact") === "1" || params.get("exact") === "true";
  const shouldAutoFocus = params.get("focus") === "search";

  const [search, setSearch] = useState("");

  useEffect(() => {
    if (!qParam) return;
    router.replace(guideSearchHref(qParam, exactParam));
  }, [exactParam, qParam, router]);

  const themesQuery = useQuery({
    queryKey: ["themes"],
    queryFn: themeApi.getThemes,
    staleTime: 60_000,
  });

  const leads = useMemo(() => selectHomeLeads(themesQuery.data), [themesQuery.data]);
  const themeRows = useMemo(
    () => buildGuideThemeRows(themesQuery.data?.items ?? [], themesQuery.data?.more ?? []),
    [themesQuery.data],
  );
  const asked = useMemo(() => selectAskedQuestions(themesQuery.data?.asked), [themesQuery.data]);

  const goToSearch = useCallback(
    (raw: string) => {
      const trimmed = raw.trim();
      if (!trimmed) return;
      router.push(guideSearchHref(trimmed));
    },
    [router],
  );

  const handleSearchSubmit = (submitted?: string) => {
    goToSearch(typeof submitted === "string" ? submitted : search);
  };

  const handleSuggestPick = (item: SuggestItem) => {
    if (item.kind === "question" && item.id) {
      router.push(questionHref(item.id));
      return;
    }
    goToSearch(item.text);
  };

  return (
    <>
      <SearchBox
        value={search}
        onChange={setSearch}
        onSubmit={handleSearchSubmit}
        onPick={handleSuggestPick}
        label="가이드 검색"
        placeholder={GUIDE_SEARCH_HINT}
        autoFocus={shouldAutoFocus}
        kinds={["question", "word"]}
      />

      {qParam || (themesQuery.isPending && !themesQuery.data) ? (
        <GuideOverviewSkeleton />
      ) : themesQuery.isError && !themesQuery.data ? (
        <StateMessage
          kind="error"
          title="가이드를 불러오지 못했어요"
          action={
            <button
              type="button"
              className={`${STATE_BUTTON} pressable`}
              onClick={() => themesQuery.refetch()}
            >
              다시 시도
            </button>
          }
        />
      ) : themeRows.length === 0 ? (
        <StateMessage kind="empty" title="등록된 주제가 없어요" />
      ) : (
        <div className={STACK}>
          <NowLeadsSection primary={leads.primary} more={leads.more} />
          <GuideThemeList items={themeRows} />
          <AskedQuestionsSection items={asked} />
        </div>
      )}
    </>
  );
}

export function AskContent() {
  return (
    <AppShell title="가이드">
      <div className={`${PAGE} ${PAGE_X} flex flex-col pb-8 pt-1 md:py-5`}>
        <h1 className="sr-only text-[24px] font-bold leading-[1.3] tracking-[-0.025em] text-fg-neutral md:not-sr-only md:mb-2 md:flex md:min-h-11 md:items-center">
          가이드
        </h1>

        <div className={STACK}>
          <Suspense fallback={<AskPageFallback />}>
            <AskContentInner />
          </Suspense>
        </div>
      </div>
    </AppShell>
  );
}
