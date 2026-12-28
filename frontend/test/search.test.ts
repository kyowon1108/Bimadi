import assert from "node:assert/strict";
import { test } from "node:test";
import { QueryClient } from "@tanstack/query-core";
import { notice } from "./helpers";
import { applySnapshotToCache } from "@/features/notices/saveCache";
import {
  buildSearchHref,
  defaultSearchTab,
  movedSearchHref,
  POPULAR_EMPTY_SEARCHES,
  parseExplicitSearchTab,
  RECOMMENDED_SEARCHES,
  searchTabCounts,
} from "@/features/search/searchParams";
import { cleanOneLineAnswer, situationDateDisplay } from "@/features/search/searchUtils";

test("legacy search URLs on /list/ and /ask/ redirect to /search/ while browse /list/ stays", () => {
  assert.equal(movedSearchHref("/list/", new URLSearchParams()), null);
  assert.equal(
    movedSearchHref("/list/", new URLSearchParams("purpose=money&sort=recent")),
    null,
  );
  assert.equal(
    movedSearchHref("/list/", new URLSearchParams("focus=search")),
    "/search/",
  );
  assert.equal(
    movedSearchHref("/list/", new URLSearchParams("q=장학금&tab=ask")),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=ask",
  );
  assert.equal(
    movedSearchHref("/list/", new URLSearchParams("q=장학금&tab=past&page=2")),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=past&page=2",
  );
  assert.equal(
    movedSearchHref("/list/", new URLSearchParams("q=장학금&tab=past&purpose=money")),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=past",
  );
  assert.equal(
    movedSearchHref("/ask/", new URLSearchParams("q=재수강&tab=past")),
    "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95&tab=past",
  );
  assert.equal(
    movedSearchHref("/list/", new URLSearchParams("q=장학금&purpose=money&sort=deadline")),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=notice&purpose=money&sort=deadline",
  );
  assert.equal(
    movedSearchHref(
      "/list/",
      new URLSearchParams("q=장학금&scope=dept&department=컴퓨터정보공학부&open=42"),
    ),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=notice&scope=dept&department=%EC%BB%B4%ED%93%A8%ED%84%B0%EC%A0%95%EB%B3%B4%EA%B3%B5%ED%95%99%EB%B6%80&open=42",
  );
  assert.equal(
    movedSearchHref("/ask/", new URLSearchParams("q=재수강")),
    "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95",
  );
  assert.equal(
    movedSearchHref("/ask/", new URLSearchParams("q=wkdgkrrma&exact=1")),
    "/search/?q=wkdgkrrma&exact=1",
  );
});

test("initial active tab follows B2 precedence: title notice -> ask -> past -> fallback notice", () => {
  assert.equal(
    defaultSearchTab({
      has_title_notice: true,
      counts: { notice: 3, upcoming: 1, ask: 10, situations: 1, past: 6 },
    }),
    "notice",
  );
  // 제목 일치 공지가 없고(예: 재수강, 토익 조건 일치) 질문이나 상황이 있으면 질문 탭을 연다
  assert.equal(
    defaultSearchTab({
      has_title_notice: false,
      counts: { notice: 1, upcoming: 0, ask: 10, situations: 0, past: 6 },
    }),
    "ask",
  );
  assert.equal(
    defaultSearchTab({
      has_title_notice: false,
      counts: { notice: 0, upcoming: 0, ask: 0, situations: 1, past: 2 },
    }),
    "ask",
  );
  // 제목 공지도 질문도 없으면 과거 공지 탭을 연다
  assert.equal(
    defaultSearchTab({
      has_title_notice: false,
      counts: { notice: 0, upcoming: 0, ask: 0, situations: 0, past: 4 },
    }),
    "past",
  );
  // 조건 일치 공지나 예정 공지만 있으면 공지 탭으로 돌아간다
  assert.equal(
    defaultSearchTab({
      has_title_notice: false,
      counts: { notice: 2, upcoming: 0, ask: 0, situations: 0, past: 0 },
    }),
    "notice",
  );
});

test("selected tab persists in URL and notice filters only attach to notice tab", () => {
  assert.equal(parseExplicitSearchTab(new URLSearchParams("q=재수강")), null);
  assert.equal(parseExplicitSearchTab(new URLSearchParams("q=재수강&tab=notice")), "notice");
  assert.equal(parseExplicitSearchTab(new URLSearchParams("q=재수강&tab=ask")), "ask");
  assert.equal(parseExplicitSearchTab(new URLSearchParams("q=재수강&tab=guide")), "ask");
  assert.equal(parseExplicitSearchTab(new URLSearchParams("q=재수강&tab=past")), "past");
  assert.equal(
    parseExplicitSearchTab(new URLSearchParams("q=장학금&purpose=money")),
    "notice",
  );

  assert.equal(
    buildSearchHref({ q: "재수강", tab: "notice" }),
    "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95&tab=notice",
  );
  assert.equal(
    buildSearchHref({
      q: "장학금",
      tab: "ask",
      purpose: "money",
      scope: "hq",
      sort: "deadline",
    }),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=ask",
  );
  assert.equal(
    buildSearchHref({
      q: "장학금",
      tab: "notice",
      purpose: "money",
      scope: "hq",
      sort: "deadline",
      page: 2,
    }),
    "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=notice&purpose=money&scope=hq&sort=deadline&page=2",
  );
});

test("tab counts and popular search words satisfy B2 three-tab and zero-result rules", () => {
  assert.deepEqual(
    searchTabCounts({ notice: 3, upcoming: 1, ask: 10, situations: 0, past: 6 }),
    { notice: 4, ask: 10, past: 6, total: 20 },
  );
  assert.deepEqual(
    searchTabCounts({ notice: 0, upcoming: 2, ask: 4, situations: 5, past: 0 }),
    { notice: 2, ask: 6, past: 0, total: 11 },
  );
  assert.deepEqual(
    searchTabCounts({ notice: 1, upcoming: 1, ask: 0, situations: 0, past: 0 }),
    { notice: 2, ask: 0, past: 0, total: 2 },
  );
  assert.deepEqual(
    searchTabCounts({ notice: 0, upcoming: 0, ask: 0, situations: 0, past: 0 }),
    { notice: 0, ask: 0, past: 0, total: 0 },
  );
  assert.equal(RECOMMENDED_SEARCHES.length >= 6 && RECOMMENDED_SEARCHES.length <= 8, true);
  assert.equal(POPULAR_EMPTY_SEARCHES.length, 4);
});

test("question one-line answer hides uncertain verification answers", () => {
  assert.equal(
    cleanOneLineAnswer("C+ 이하만 재수강할 수 있어요"),
    "C+ 이하만 재수강할 수 있어요",
  );
  assert.equal(cleanOneLineAnswer("확인 필요"), "");
  assert.equal(cleanOneLineAnswer("학과 사무실에 확인이 필요해요"), "");
  assert.equal(cleanOneLineAnswer("   "), "");
});

test("situation date display shows urgent D-day, future window, or expected month without inventing dates", () => {
  const now = "2026-12-28T10:00:00";

  const urgent = situationDateDisplay(
    {
      when: {
        starts_at: "2026-12-20T09:00:00",
        starts_on: "2026-12-20",
        ends_at: "2026-12-30T18:00:00",
        note: "1차 신청",
        parts: [],
        notice_id: "n1",
        deadline: "1차 신청",
      },
      big: "~12.30 (수)",
    },
    now,
  );
  assert.equal(urgent.due, "D-2");
  assert.equal(urgent.urgent, true);
  assert.ok(urgent.date.includes("12.30"));

  const future = situationDateDisplay(
    {
      when: {
        starts_at: "2027-01-20T10:00:00",
        starts_on: "2027-01-20",
        ends_at: "2027-01-26T17:00:00",
        note: "복학 신청",
        parts: [],
        notice_id: "n2",
        deadline: "복학 신청",
      },
      big: "1.20 ~ 1.26",
    },
    now,
  );
  assert.equal(future.due, "");
  assert.equal(future.urgent, false);
  assert.ok(future.date.includes("1.20"));

  const expectedMonth = situationDateDisplay({ when: null, big: "1월 하순 예정" }, now);
  assert.deepEqual(expectedMonth, { due: "", urgent: false, date: "1월 하순 예정" });

  const nonDateText = situationDateDisplay({ when: null, big: "KLAS에서 상시 신청" }, now);
  assert.deepEqual(nonDateText, { due: "", urgent: false, date: "" });
});

test("찾기 결과에서 찜하면 그 자리의 책갈피가 바로 채워진다", () => {
  const qc = new QueryClient();
  const found = { ...notice(), id: "n1", bookmarked: false };
  const all = ["search", "all", "장학금", false];
  const filtered = ["search", "notices", "장학금", false, "money"];
  const past = ["search", "past", "장학금", false, 1];
  qc.setQueryData(all, { notices: [found], questions: [] });
  qc.setQueryData(filtered, { items: [found] });
  qc.setQueryData(past, { items: [found] });
  applySnapshotToCache(qc, "n1", { bookmarked: true, bookmarkRecord: null });
  assert.equal(qc.getQueryData<{ notices: { bookmarked: boolean }[] }>(all)?.notices[0].bookmarked, true);
  assert.equal(qc.getQueryData<{ items: { bookmarked: boolean }[] }>(filtered)?.items[0].bookmarked, true);
  assert.equal(qc.getQueryData<{ items: { bookmarked: boolean }[] }>(past)?.items[0].bookmarked, false);
});
