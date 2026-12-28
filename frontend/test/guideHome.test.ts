import assert from "node:assert/strict";
import { test } from "node:test";
import {
  buildGuideThemeRows,
  formatLeadRowWhen,
  GUIDE_SEARCH_HINT,
  guideSearchHref,
  leadRowLabel,
  selectAskedQuestions,
  selectHomeLeads,
} from "@/features/themes/home/guideHomeModel";
import type { LeadSituation, ThemesResponse } from "@/features/themes/themeApi";
import { MORE_ORDER, THEME_ORDER, themePhoto, themeSituationNames } from "@/features/themes/themeMeta";
import { period } from "./helpers";

function leadItem(overrides: Partial<LeadSituation> & Pick<LeadSituation, "theme" | "id" | "tab">): LeadSituation {
  return {
    theme_title: "복학, 휴학",
    mascot: "academic-2",
    label: overrides.tab,
    big: "",
    small: "",
    when: null,
    ...overrides,
  };
}

test("guide search uses unified search route and placeholder", () => {
  assert.equal(GUIDE_SEARCH_HINT, "장학금, 휴학, 공모전");
  assert.equal(guideSearchHref("복학 신청"), "/search/?q=%EB%B3%B5%ED%95%99+%EC%8B%A0%EC%B2%AD&tab=ask");
  assert.equal(guideSearchHref("휴학", true), "/search/?q=%ED%9C%B4%ED%95%99&exact=1&tab=ask");
});

test("selectHomeLeads keeps one primary and up to two unique extra leads", () => {
  const first = leadItem({ theme: "tuition", id: "national", tab: "국가장학금", label: "국가장학금 신청" });
  const dup = leadItem({ theme: "tuition", id: "national", tab: "국가장학금", label: "국가장학금 신청" });
  const second = leadItem({ theme: "leave", id: "return", tab: "복학 신청", label: "복학" });
  const sameLabel = leadItem({ theme: "leave", id: "return-alt", tab: "군 복학", label: "복학" });
  const third = leadItem({ theme: "major", id: "double", tab: "다전공 신청", label: "다전공" });
  const fourth = leadItem({ theme: "enroll", id: "course", tab: "수강신청", label: "수강신청" });

  const data: ThemesResponse = {
    items: [],
    more: [],
    leads: [first, dup, second, sameLabel, third, fourth],
  };

  const result = selectHomeLeads(data);
  assert.equal(result.primary?.id, "national");
  assert.deepEqual(
    result.more.map((l) => l.id),
    ["return", "double"],
  );
});

test("selectHomeLeads falls back to single lead when leads is absent", () => {
  const only = leadItem({ theme: "leave", id: "return", tab: "복학 신청" });
  const result = selectHomeLeads({ items: [], more: [], lead: only });
  assert.equal(result.primary?.id, "return");
  assert.deepEqual(result.more, []);
});

test("formatLeadRowWhen formats period and marks only open deadlines within 3 days urgent", () => {
  const now = "2026-12-28T12:00";
  const futureRange = leadItem({
    theme: "leave",
    id: "return",
    tab: "복학 신청",
    when: period({ starts_at: "2027-02-01", ends_at: "2027-02-26" }),
  });
  assert.deepEqual(formatLeadRowWhen(futureRange, now), { text: "2.1 ~ 2.26", urgent: false });

  const closingSoon = leadItem({
    theme: "tuition",
    id: "national",
    tab: "국가장학금",
    when: period({ starts_at: "2026-11-24T09:00", ends_at: "2026-12-30T18:00" }),
  });
  assert.deepEqual(formatLeadRowWhen(closingSoon, now), { text: "11.24 ~ 12.30 18시", urgent: true });

  const notYetOpenedSoon = leadItem({
    theme: "enroll",
    id: "one",
    tab: "수강신청",
    when: period({ starts_at: "2026-12-30T10:00", ends_at: "2026-12-30T15:00" }),
  });
  assert.deepEqual(formatLeadRowWhen(notYetOpenedSoon, now), { text: "12.30 10~15시", urgent: false });

  const fallback = leadItem({ theme: "grad", id: "g", tab: "졸업", big: "2월 중", when: null });
  assert.deepEqual(formatLeadRowWhen(fallback, now), { text: "2월 중", urgent: false });
  assert.equal(leadRowLabel(fallback), "졸업");
});

test("buildGuideThemeRows orders six themes then three more topics with unique ids", () => {
  const items = [
    {
      id: "earn",
      title: "근로, 인턴",
      notice_count: 1,
      question_count: 2,
      situations: [{ id: "w", tab: "국가근로" }],
    },
    {
      id: "tuition",
      title: "등록금, 장학금",
      notice_count: 5,
      question_count: 10,
      situations: [
        { id: "a", tab: "국가장학금" },
        { id: "b", tab: "성적장학금" },
        { id: "c", tab: "등록금 납부" },
        { id: "d", tab: "학자금 대출" },
      ],
    },
    { id: "tuition", title: "등록금, 장학금", notice_count: 5, question_count: 10 },
  ];
  const more = [
    { id: "office", title: "증명서, 상담", summary: "학생증, KLAS 계정", question_count: 4 },
    { id: "exchange", title: "교환학생", summary: "파견 선발, 학점 인정", question_count: 3 },
    { id: "campus", title: "학교생활", summary: "기숙사, 도서관", question_count: 2 },
  ];

  const rows = buildGuideThemeRows(items, more);
  assert.deepEqual(
    rows.map((r) => r.id),
    ["tuition", "earn", "exchange", "campus", "office"],
  );
  assert.equal(rows[0]?.summary, "국가장학금, 성적장학금, 등록금 납부");
  assert.equal(rows[2]?.summary, "파견 선발, 학점 인정");
  assert.equal(rows[2]?.href, "/theme/?id=exchange");
});

test("themeSituationNames limits to three names and skips matching theme title", () => {
  const summary = themeSituationNames({
    id: "grad",
    title: "졸업",
    notice_count: 0,
    question_count: 0,
    situations: [
      { id: "self", tab: "졸업" },
      { id: "a", tab: "졸업요건" },
      { id: "b", tab: "졸업유예" },
      { id: "c", tab: "조기졸업" },
      { id: "d", tab: "학위수여" },
    ],
  });
  assert.equal(summary, "졸업요건, 졸업유예, 조기졸업");

  const withComma = themeSituationNames({
    id: "enroll",
    title: "수강신청",
    notice_count: 0,
    question_count: 0,
    situations: [
      { id: "apply", tab: "수강신청" },
      { id: "change", tab: "수강정정 및 포기" },
      { id: "retake", tab: "재수강, 성적" },
      { id: "season", tab: "계절학기" },
    ],
  });
  assert.equal(withComma, "수강정정 및 포기 | 재수강, 성적 | 계절학기");
});

test("all nine themes have mascot images", () => {
  for (const id of [...THEME_ORDER, ...MORE_ORDER]) {
    const still = themePhoto(id);
    assert.ok(still.src.startsWith("/mascot/"));
    assert.notEqual(still.backdrop, "transparent");
  }
});

test("selectAskedQuestions deduplicates by id and text and caps at three", () => {
  const asked = [
    { id: "q1", question: "질문 1" },
    { id: "q1", question: "질문 1 중복 id" },
    { id: "q2", question: "질문 1" },
    { id: "q3", question: "질문 2" },
    { id: "q4", question: "질문 3" },
    { id: "q5", question: "질문 4" },
  ];
  assert.deepEqual(
    selectAskedQuestions(asked).map((q) => q.id),
    ["q1", "q3", "q4"],
  );
});

test("heroNoticeHiddenByButton does not hide hero notice when apply alert replaces the button", async () => {
  const { heroNoticeHiddenByButton } = await import("@/features/themes/situationModel");
  assert.equal(
    heroNoticeHiddenByButton({
      notice: { id: "n1" },
      action: null,
      apply: null,
    }),
    "n1",
  );
  assert.equal(
    heroNoticeHiddenByButton({
      notice: { id: "n1" },
      action: { label: "신청하러 가기", url: "https://example.com" },
      apply: null,
    }),
    "",
  );
  assert.equal(
    heroNoticeHiddenByButton({
      notice: { id: "n1" },
      action: null,
      apply: { key: "earn/work", step: "신청", told: "합격자 발표" },
    }),
    "",
  );
});
