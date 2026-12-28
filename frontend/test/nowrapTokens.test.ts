import assert from "node:assert/strict";
import { test } from "node:test";
import {
  nowrapParts,
  shouldKeepUnbroken,
  splitNowrapTokens,
} from "@/features/questions/detail/nowrapTokens";

test("keeps Korean date ranges together without breaking mid-range", () => {
  const cases = [
    "신청 기간은 2027년 2월 1일~26일입니다.",
    "접수는 2026년 10월 22일~11월 5일이에요.",
    "복학은 2월 18일~19일에 열려요.",
    "등록은 2.1~2.26이에요.",
  ];
  const expected = [
    "2027년 2월 1일~26일",
    "2026년 10월 22일~11월 5일",
    "2월 18일~19일",
    "2.1~2.26",
  ];

  for (let i = 0; i < cases.length; i += 1) {
    const parts = splitNowrapTokens(cases[i]);
    const matched = parts.filter((_, idx) => idx % 2 === 1);
    assert.deepEqual(matched, [expected[i]]);
    assert.equal(shouldKeepUnbroken(matched[0]), true);
  }
});

test("still groups weekday dates and phone numbers", () => {
  const parts = splitNowrapTokens("마감은 2026.9.14.(월)이고 문의는 02-940-5150입니다.");
  assert.deepEqual(
    parts.filter((_, idx) => idx % 2 === 1),
    ["2026.9.14.(월)", "02-940-5150"],
  );
  assert.equal(shouldKeepUnbroken("2026.9.14.(월)"), true);
  assert.equal(shouldKeepUnbroken("02-940-5150"), true);
});

test("allows long middot phrases to wrap naturally", () => {
  assert.equal(shouldKeepUnbroken("인공지능융합·전자정보·공과대학"), false);
  assert.equal(shouldKeepUnbroken("신·편·재입학생"), true);
});

test("splits long Korean date ranges at the tilde so neither date breaks mid-way", () => {
  assert.deepEqual(nowrapParts("2026년 12월 21일~2027년 2월 26일"), [
    "2026년 12월 21일",
    "~2027년 2월 26일",
  ]);
  assert.deepEqual(nowrapParts("2026년 12월 22일~2027년 3월 1일"), [
    "2026년 12월 22일",
    "~2027년 3월 1일",
  ]);
  assert.deepEqual(nowrapParts("2027년 2월 1일~26일"), ["2027년 2월 1일~26일"]);
});
