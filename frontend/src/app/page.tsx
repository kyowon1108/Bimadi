"use client";

import { ForkKnife, MagnifyingGlass } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ComingSoon } from "@/features/notices/ComingSoon";
import { homeSections } from "@/features/notices/homeSections";
import { NoticeRow, NoticeRowSkeleton } from "@/features/notices/NoticeRow";
import { PosterShelf } from "@/features/notices/PosterShelf";
import { PosterTile, PosterTileSkeleton } from "@/features/notices/PosterTile";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { HomeFooter } from "@/features/reports/HomeFooter";
import { rememberSavedCount, useLastSavedCount } from "@/features/saved/savedCount";
import { HOME_TASKS, HomeTasks, HomeTasksSkeleton } from "@/features/term/HomeTasks";
import { mineNow } from "@/features/term/termText";
import { useTerm } from "@/features/term/useTerm";
import { api } from "@/shared/api/client";
import { AppShell, TOP_BAR_ICON_BUTTON } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";
import { SearchLink } from "@/features/search/SearchLink";
import { SectionHead } from "@/shared/ui/SectionHead";
import { SkeletonGroup } from "@/shared/ui/Skeleton";

const SEARCH = "/list/?focus=search";
const MEALS_LINK =
  "pressable inline-flex min-h-11 shrink-0 items-center gap-1 whitespace-nowrap rounded-[8px] px-2.5 text-[15px] font-semibold text-fg-neutral hover:bg-layer-fill-pressed";
// 데스크톱에서 두 줄로 나뉠 때 둘째 줄 맨 위에도 선이 없어야 한다
const ROWS =
  "lg:grid lg:grid-cols-2 lg:gap-x-12 lg:[&>*:nth-child(2)]:border-t-0 [@media(min-width:1280px)_and_(max-height:899px)]:[&>*:nth-child(n+5)]:hidden";
// 할 일이 있으면 그만큼 아래 두 칸에서 줄을 하나 줄인다
const ROWS_WITH_TODO = "[@media(min-width:1280px)_and_(max-height:899px)]:[&>*:nth-child(n+3)]:hidden [@media(min-width:1280px)_and_(max-height:1049px)]:[&>*:nth-child(n+5)]:hidden";
const COMING_WITH_TODO = "[@media(min-width:1280px)_and_(max-height:899px)]:[&_li:nth-child(n+2)]:hidden [@media(min-width:1280px)_and_(max-height:1049px)]:[&_li:nth-child(n+3)]:hidden";
const LOWER = "xl:grid xl:grid-cols-3 xl:gap-x-12 xl:px-10";
const LATEST = "mt-9 px-5 md:px-10 xl:col-span-2 xl:px-0";
const COMING =
  "mt-9 px-5 md:px-10 xl:px-0 [@media(min-width:1280px)_and_(max-height:899px)]:[&_li:nth-child(n+3)]:hidden";
const TODO_BOX = `mb-7 ${PAGE_X} xl:mb-4`;

function MealsLink() {
  return (
    <Link href="/meals/" className={MEALS_LINK}>
      <ForkKnife size={22} aria-hidden />
      학식
    </Link>
  );
}

/** 할 일을 이만큼 기다렸다가 목록과 한 번에 그린다. 늦으면 목록부터 보인다. */
const TODO_WAIT_MS = 1500;

/** 화면을 연 지 `ms`가 지났는가. 첫 화면에서는 문서가 열리기 시작한 때부터 센다. */
function useWaitedFor(ms: number, active: boolean): boolean {
  const [passed, setPassed] = useState(false);
  useEffect(() => {
    if (!active) return;
    const timer = setTimeout(() => setPassed(true), Math.max(0, ms - (performance.now() < ms ? performance.now() : 0)));
    return () => clearTimeout(timer);
  }, [active, ms]);
  return passed;
}

/**
 * 홈에 세울 내 할 일. 받은 때의 것으로 정해 두고, 머무는 동안 새로 생긴 것은 다음에 왔을 때 넣는다.
 * 홈에서 등록하자마자 맨 위에 끼어들면 누른 카드가 밀려나고 사라진다.
 */
function useHomeTasks(isStudent: boolean, studentId: string) {
  const term = useTerm();
  const [first, setFirst] = useState<string[] | null>(null);
  const [owner, setOwner] = useState(studentId);
  if (owner !== studentId) {
    setOwner(studentId);
    setFirst(null);
  }
  // 다른 탭이나 앱에 다녀온 것은 다시 온 것이다
  useEffect(() => {
    const back = () => document.visibilityState === "visible" && setFirst(null);
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, []);
  const tasks = useMemo(() => mineNow(term.data?.now ?? []), [term.data]);
  if (first === null && (term.data || term.isError) && !term.isFetching) setFirst(tasks.map((t) => t.key));
  const pending = isStudent && term.isPending;
  const waited = useWaitedFor(TODO_WAIT_MS, pending);
  return {
    todo: useMemo(() => (first ? tasks.filter((t) => first.includes(t.key)) : tasks), [first, tasks]),
    pending,
    waiting: pending && !waited,
  };
}

/** 홈은 세 칸이다. 놓치면 안 되는 것, 새로 올라온 것, 곧 올라올 것. 나머지는 다른 메뉴가 맡는다. */
export default function HomePage() {
  const savedCount = useLastSavedCount();
  const { data: me, isPending: mePending } = useQuery({ queryKey: ["me"], queryFn: api.getMe });
  const feed = useQuery({
    queryKey: ["notices", "home"],
    queryFn: () => api.getNotices({ purpose: "all", sort: "deadline" }),
  });
  const { todo, pending, waiting } = useHomeTasks(mePending || Boolean(me?.student), me?.student?.id ?? "");
  const loading = feed.isPending || mePending || waiting;

  useEffect(() => {
    if (!me) return; // 내 정보를 받지 못한 것은 찜이 없는 것이 아니다
    if (!me.student) {
      if (savedCount > 0) rememberSavedCount(0);
      return;
    }
    if (savedCount === 0 && feed.data) {
      const bookmarked = feed.data.items.filter((n) => n.bookmarked).length;
      if (bookmarked > 0) rememberSavedCount(bookmarked);
    }
  }, [feed.data, me, savedCount]);

  const { soon, latest } = useMemo(
    () => homeSections(feed.data?.items ?? [], undefined, todo.slice(0, HOME_TASKS)),
    [feed.data, todo],
  );

  return (
    <AppShell
      actions={
        <>
          <MealsLink />
          <Link href={SEARCH} aria-label="검색" className={`pressable ${TOP_BAR_ICON_BUTTON}`}>
            <MagnifyingGlass size={24} aria-hidden />
          </Link>
        </>
      }
    >
      <div className={`home-fit ${PAGE} pb-8 md:pt-6 xl:pb-0`} data-todo={todo.length > 0 ? "yes" : loading || pending ? "maybe" : "no"}>
        <h1 className="sr-only">홈</h1>
        <div className={`mb-7 hidden items-center gap-4 md:flex ${PAGE_X}`}>
          <SearchLink href={SEARCH} placeholder="장학금, 휴학, 공모전" className="min-w-0 flex-1" />
          <MealsLink />
        </div>

        {loading ? (
          <div key="loading">
            <HomeTasksSkeleton className={`home-todo-slot ${TODO_BOX}`} />
            <section aria-labelledby="soon-loading">
              <div className={PAGE_X}>
                <SectionHead id="soon-loading" title="이번 주 마감" />
              </div>
              <SkeletonGroup
                label="공지 불러오는 중"
                className="mt-2 flex gap-3 overflow-hidden px-5 md:gap-5 md:px-10"
              >
                {[1, 2, 3, 4, 5, 6].map((k) => (
                  <div key={k} className="shrink-0">
                    <PosterTileSkeleton />
                  </div>
                ))}
              </SkeletonGroup>
            </section>
            <div className={LOWER}>
              <section aria-labelledby="latest-loading" className={LATEST}>
                <SectionHead id="latest-loading" title="새로 올라온 공지" />
                <SkeletonGroup className={ROWS}>
                  {[1, 2, 3, 4, 5, 6].map((k) => (
                    <NoticeRowSkeleton key={k} thumb />
                  ))}
                </SkeletonGroup>
              </section>
            </div>
            <HomeFooter />
          </div>
        ) : (
          <div key="ready">
            {/* 목록이 먼저 온 때에도 할 일 자리는 지킨다 */}
            {pending ? (
              <HomeTasksSkeleton className={`home-todo-slot ${TODO_BOX}`} />
            ) : (
              <HomeTasks tasks={todo} className={TODO_BOX} />
            )}
            {feed.isError && !feed.data ? (
              <StateMessage
                kind="error"
                title="공지를 불러오지 못했어요"
                action={
                  <button type="button" className={STATE_BUTTON} onClick={() => feed.refetch()}>
                    다시 시도
                  </button>
                }
              />
            ) : soon.length + latest.length === 0 ? (
              <StateMessage kind="empty" title="아직 올라온 공지가 없어요" />
            ) : (
              <>
                {soon.length > 0 && (
                  <section aria-labelledby="soon">
                    <div className={PAGE_X}>
                      <SectionHead id="soon" title="이번 주 마감" href="/list/" />
                    </div>
                    <div className="mt-2">
                      <PosterShelf label="이번 주 마감" keep="home">
                        {soon.map((n) => (
                          <li key={n.id}>
                            <PosterTile notice={n} />
                          </li>
                        ))}
                      </PosterShelf>
                    </div>
                  </section>
                )}
                <div className={LOWER}>
                  {latest.length > 0 && (
                    <section aria-labelledby="latest" className={LATEST}>
                      <SectionHead id="latest" title="새로 올라온 공지" href="/list/?sort=recent" />
                      <div className={`${ROWS} ${todo.length > 0 ? ROWS_WITH_TODO : ""}`}>
                        {latest.map((n) => (
                          <NoticeRow key={n.id} notice={n} thumb />
                        ))}
                      </div>
                    </section>
                  )}
                  <ComingSoon student={me?.student} className={`${COMING} ${todo.length > 0 ? COMING_WITH_TODO : ""}`} />
                </div>
              </>
            )}
            <HomeFooter />
          </div>
        )}
      </div>
    </AppShell>
  );
}
