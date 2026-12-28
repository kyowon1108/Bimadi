// 가이드의 대표 카드와 단계 날짜(규격 R4-7, R4-8, R4-9).
import assert from "node:assert/strict";
import { test } from "node:test";
import { formatHeroPeriod, formatPartDay, formatStepPeriod } from "@/features/guide/periodFormat";
import { period } from "./helpers";

const TODAY = "2026-12-28";
const NOW = "2026-12-28T12:50";
const SMALL = "학년·학과마다 날이 달라요";

const FIRST = { name: "인공지능융합대학, 공과대학, 인문사회과학대학, 경영대학", starts_at: "2027-02-18T10:00", ends_at: "2027-02-18T15:00" };
const SECOND = { name: "전자정보공과대학, 자연과학대학, 정책법학대학, 참빛인재대학", starts_at: "2027-02-19T10:00", ends_at: "2027-02-19T15:00" };
const split = period({ starts_at: "2027-02-18T10:00", ends_at: "2027-02-19T15:00", parts: [FIRST, SECOND] });

// 이름이 다른 신청 둘이 갈린 날로 온 것. 서버가 막지만 화면도 하루짜리로 그리지 않는다
const FIRST_ROUND = { name: "1차 신청", starts_at: "2026-11-24T09:00", ends_at: "2027-01-07T18:00" };
const RETURNING = { name: "복학 신청", starts_at: "", ends_at: "2027-02-01" };
const mixed = period({ starts_at: "2026-11-24T09:00", ends_at: "2027-02-01", parts: [FIRST_ROUND, RETURNING] });

test("an open deadline says until when", () => {
  const open = period({ starts_at: "2026-11-24T09:00", ends_at: "2027-01-07T18:00" });
  assert.deepEqual(formatHeroPeriod(open, TODAY, "1차에 신청해요", "", NOW), {
    headline: "1월 7일까지",
    sub: ["18시 마감", "D-10"],
  });
  assert.deepEqual(formatHeroPeriod(open, "2027-01-06", "", "", "2027-01-06T09:00"), {
    headline: "1월 7일까지",
    sub: ["18시 마감", "내일"],
  });
  assert.deepEqual(formatHeroPeriod(open, "2027-01-07", "", "", "2027-01-07T09:00"), {
    headline: "오늘까지",
    sub: ["18시 마감"],
  });
  assert.deepEqual(formatHeroPeriod(open, "2027-01-07", "", "", "2027-01-07T18:01"), {
    headline: "마감",
    sub: ["1.7 (목) 18시"],
  });
});

test("before it opens the card says when it opens", () => {
  const later = period({ starts_at: "2027-02-01", ends_at: "2027-02-26" });
  assert.deepEqual(formatHeroPeriod(later, TODAY, "", "", NOW), {
    headline: "2월 1일에 열려요",
    sub: ["D-35", "2.26 (금)까지"],
  });
  const oneDay = period({ starts_at: "2027-02-22T10:00", ends_at: "2027-02-22T15:00" });
  assert.deepEqual(formatHeroPeriod(oneDay, TODAY, "", "", NOW), {
    headline: "2월 22일",
    sub: ["10시~15시", "D-56"],
  });
});

test("split days are named by their days", () => {
  assert.deepEqual(formatHeroPeriod(split, TODAY, "공고부터 봐요", SMALL, NOW), {
    headline: "2월 18~19일",
    sub: ["D-52", SMALL],
  });
});

test("on a split day the card says whose day it is", () => {
  assert.deepEqual(formatHeroPeriod(split, "2027-02-18", "", SMALL, "2027-02-18T09:00"), {
    headline: "오늘",
    sub: ["10시~15시", FIRST.name],
  });
  assert.deepEqual(formatHeroPeriod(split, "2027-02-18", "", SMALL, "2027-02-18T11:00"), {
    headline: "오늘",
    sub: ["15시 마감", FIRST.name],
  });
  // 첫 날이 끝나면 남은 날로 넘어간다
  assert.deepEqual(formatHeroPeriod(split, "2027-02-18", "", SMALL, "2027-02-18T15:01"), {
    headline: "2월 19일",
    sub: ["내일", SMALL],
  });
});

test("a part that runs for weeks is not today", () => {
  const copy = formatHeroPeriod(mixed, TODAY, "1차에 신청해요", "재학생은 1차에 해야 해요", NOW);
  assert.deepEqual(copy, { headline: "1월 7일까지", sub: ["18시 마감", "D-10"] });
  assert.notEqual(copy.headline, "오늘");
});

test("a part shows its own day", () => {
  assert.equal(formatPartDay(FIRST_ROUND), "~1.7 (목) 18시");
  assert.equal(formatPartDay(RETURNING), "2.1 (월)");
  assert.equal(formatPartDay(FIRST), "2.18 (목) 10시~15시");
  assert.equal(formatPartDay({ name: "", starts_at: "2027-03-11T13:00", ends_at: "2027-03-11T17:30" }), "3.11 (목) 13시~17:30");
});

test("a step with split days shows days only", () => {
  assert.equal(formatStepPeriod(split, "", NOW), "2.18 ~ 2.19");
  assert.equal(formatStepPeriod(split, "", "2027-02-18T15:01"), "2.19");
  // 하루짜리가 아니면 남은 첫 마감만 쓴다. 다른 신청의 날까지 잇지 않는다
  assert.equal(formatStepPeriod(mixed, "", NOW), "11.24 ~ 1.7 18시");
});

test("a step writes one period or the words it was given", () => {
  assert.equal(formatStepPeriod(period({ starts_at: "2027-02-22T10:00", ends_at: "2027-02-22T15:00" }), "", NOW), "2.22 10~15시");
  assert.equal(formatStepPeriod(period({ starts_at: "2027-02-01", ends_at: "2027-02-26" }), "", NOW), "2.1 ~ 2.26");
  assert.equal(formatStepPeriod(period({ ends_at: "2027-01-07T18:00" }), "", NOW), "~ 1.7 18시");
  assert.equal(formatStepPeriod(null, "입영 15일 전부터", NOW), "입영 15일 전부터");
});
