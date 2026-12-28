import assert from "node:assert/strict";
import { test } from "node:test";
import { foldOthersDays } from "@/features/notices/scheduleFold";
import { groupSchedule } from "@/features/notices/scheduleGroups";
import { dueColumn } from "@/shared/lib/format";
import type { DeadlineItem } from "@/shared/api/types";
import { deadline } from "./helpers";

type Row = [label: string, starts: string | null, ends: string];
const items = (rows: Row[]) => rows.map(([label, starts, ends]) => deadline(ends, starts, label));
const seen = (list: DeadlineItem[], closed: (d: DeadlineItem) => boolean = () => false) =>
  groupSchedule(list, (d) => d, closed).map((g) => [
    g.title,
    ...g.lines.map((l) => [l.name, l.detail].filter(Boolean).join(" / ") + (l.daily ? " 매일" : "")),
  ]);

const ENROLL = items([
  ["가온대, 나래대 2~4학년(건축학과 5학년) 수강신청", "2027-02-18T10:00", "2027-02-18T15:00"],
  ["1학년(신입생, 재학생) 수강신청", "2027-02-22T10:00", "2027-02-22T15:00"],
  ["2.23. 이후 복학, 미신청 재학생 수강신청(매일 10~15시)", "2027-02-24T10:00", "2027-02-26T15:00"],
  ["전체 재학생 수강 정정(매일 10~17시)", "2027-03-02T10:00", "2027-03-08T17:00"],
  ["폐강 교과목 수강 정정 (1일차)", "2027-03-11T13:00", "2027-03-11T17:00"],
  ["폐강 교과목 수강정정 (2일차)", "2027-03-12T10:00", "2027-03-12T17:00"],
  ["수강포기 신청(매일 09~17시)", "2027-03-16T09:00", "2027-03-22T17:00"],
]);

test("the same work is grouped and its name is written once", () => {
  assert.deepEqual(seen(ENROLL), [
    [
      "수강신청",
      "가온대, 나래대 / 2~4학년(건축학과 5학년)",
      "1학년 / 신입생, 재학생",
      "2.23. 이후 복학, 미신청 재학생 매일",
    ],
    ["수강 정정", "전체 재학생 매일", "폐강 교과목 1일차", "폐강 교과목 2일차"],
    ["수강포기", "수강포기 신청 매일"],
  ]);
});

test("passed days go last inside the group, and a finished group goes last", () => {
  const passed = (until: string) => (d: DeadlineItem) => d.ends_at < until;
  assert.deepEqual(seen(ENROLL, passed("2027-02-19"))[0].slice(1), [
    "1학년 / 신입생, 재학생",
    "2.23. 이후 복학, 미신청 재학생 매일",
    "가온대, 나래대 / 2~4학년(건축학과 5학년)",
  ]);
  assert.deepEqual(
    seen(ENROLL, passed("2027-03-01")).map((g) => g[0]),
    ["수강 정정", "수강포기", "수강신청"],
  );
});

test("names stay whole when it is not clear that they are the same work", () => {
  // 앞부분이 누구의 날인지 읽히지 않는다
  assert.deepEqual(seen(items([["파이썬 기초 신청", null, "2027-01-04"], ["자바 기초 신청", null, "2027-01-05"]])), [
    ["", "파이썬 기초 신청", "자바 기초 신청"],
  ]);
  // 같은 이름 사이에 다른 일이 낀다
  assert.deepEqual(
    seen(
      items([
        ["재학생 참가신청", null, "2026-12-07"],
        ["계획서 제출", null, "2027-01-15"],
        ["복학생 참가신청", null, "2027-03-12"],
      ]),
    ),
    [["", "재학생 참가신청", "계획서 제출", "복학생 참가신청"]],
  );
  // 하나는 누구의 날인지 적지 않았다
  assert.deepEqual(seen(items([["수강신청", null, "2027-02-18"], ["1학년 수강신청", null, "2027-02-22"]])), [
    ["", "수강신청", "1학년 수강신청"],
  ]);
  assert.deepEqual(seen(items([["1차 신청", null, "2027-01-07"], ["신청", null, "2027-01-20"]])), [
    ["", "1차 신청", "신청 마감"],
  ]);
  assert.deepEqual(seen(items([["2~4학년(AI·공대)", null, "2027-02-18"], ["합격자 교육(예정)", null, "2027-02-19"]])), [
    ["", "2~4학년(AI, 공대)", "합격자 교육(예정)"],
  ]);
});

test("a daily time that differs from the period stays in the name", () => {
  assert.deepEqual(seen(items([["창구 접수(매일 9~12시)", "2027-02-01T10:00", "2027-02-03T15:00"]])), [
    ["", "창구 접수(매일 9~12시)"],
  ]);
});

test("a pair of college and grade is not split apart", () => {
  assert.deepEqual(
    seen(
      items([
        ["인문대 1학년, 공대 2학년 수강신청", null, "2027-02-18"],
        ["전체 학생 수강신청", null, "2027-02-19"],
        ["추가 신청", null, "2027-02-20"],
      ]),
    ),
    [
      ["수강신청", "인문대 1학년, 공대 2학년", "전체 학생"],
      ["", "추가 신청"],
    ],
  );
});

test("days that end together are put in the order they open", () => {
  const order = (now: string) =>
    groupSchedule(
      items([
        ["졸업불가자 휴학", "2027-02-24", "2027-02-26"],
        ["일반휴학", "2027-02-10T00:00", "2027-02-26T23:59"],
        ["서류 제출", null, "2027-02-26T17:00"],
        ["창구 접수", "2027-02-26T10:00", "2027-02-26T12:00"],
      ]),
      (d) => d,
      () => false,
      now,
    ).flatMap((g) => g.lines.map((l) => l.name));
  assert.deepEqual(order("2026-12-29T19:00"), ["서류 제출", "일반휴학", "졸업불가자 휴학", "창구 접수"]);
  // 둘 다 열리면 끝나는 시각만 견준다
  assert.deepEqual(order("2027-02-25T09:00"), ["서류 제출", "졸업불가자 휴학", "일반휴학", "창구 접수"]);
});

test("hours in the name are not written twice", () => {
  assert.deepEqual(
    seen(
      items([
        ["재학생 수강신청(10:00~15:00)", "2027-02-18T10:00", "2027-02-18T15:00"],
        ["복학생 수강신청(10~15시)", "2027-02-19T10:00", "2027-02-20T15:00"],
      ]),
    ),
    [["수강신청", "재학생", "복학생 / 10~15시"]],
  );
});

/** 등록한 것을 이름의 앞부분으로 고르고, 접히는 줄의 이름을 돌려준다. 접지 않으면 `null`이다. */
function folded(rows: Row[], picks: string[], registered = picks.length): string[] | null {
  const list = items(rows);
  const picked = (d: DeadlineItem) => picks.some((p) => d.label.startsWith(p));
  const shown = foldOthersDays(groupSchedule(list, (d) => d), picked, registered);
  if (!shown) return null;
  const left = new Set(shown.flatMap((g) => g.lines.map((l) => l.deadline.label)));
  return list.map((d) => d.label).filter((label) => !left.has(label));
}
const on = (label: string, day: number): Row => [label, null, `2027-02-${day}`];

test("only other people's days of the registered work are folded", () => {
  const rows = [
    on("가온대, 나래대 2~4학년(건축학과 5학년) 수강신청", 10),
    on("다솜대, 라온대 2~4학년(건축학과 5학년) 수강신청", 11),
    on("1학년(신입생, 재학생) 수강신청", 12),
    on("전체 학생, 편입생, 타 학과 교과목 수강신청", 13),
    on("2.13. 이후 복학, 미신청 재학생 수강신청", 14),
    on("전체 재학생 수강 정정", 15),
    on("폐강 교과목 수강 정정", 16),
    on("수강포기 신청", 17),
  ];
  // 모두의 날, 못 한 사람의 날, 다른 일은 남는다
  assert.deepEqual(folded(rows, ["다솜대"]), [rows[0][0], rows[2][0]]);
  assert.deepEqual(folded(rows, ["1학년"]), [rows[0][0], rows[1][0]]);
  // 학년도 대학도 적히지 않은 날만 등록했으면 누구인지 모른다
  assert.equal(folded(rows, ["전체 학생"]), null);
  assert.equal(folded(rows, ["전체 재학생"]), null);
  assert.equal(folded(rows, []), null);
  assert.equal(folded(rows, ["다솜대", "전체 학생"]), null);
  // 등록한 둘 가운데 하나가 공지에서 사라졌다
  assert.equal(folded(rows, ["다솜대"], 2), null);
  // 서로 다른 학년을 함께 등록했으면 둘 모두와 겹치지 않는 날만 접는다
  assert.deepEqual(folded(rows, ["다솜대", "1학년"]), [rows[0][0]]);
});

test("a day that may still be mine is not folded", () => {
  const pairs: [mine: string, ...others: string[]][] = [
    ["1학년", "가온대", "1~2, 4학년", "2학년 및 1학년"],
    [
      "3학년",
      ...["2학년 이상 재학생", "2027학년도 신입생", "인문대 3학년, 공대 2학년", "2~4·건축5학년"],
      ...["2학년~4학년", "3～4학년", "3–4학년", "3/4학년", "3 및 4학년", "1학년·편입생", "전체 1학년"],
      ...["1학년(3학년 포함)", "1학년(미신청자)", "1학년 교과목", "신입생", "1학년(신입생, 편입생)"],
    ],
    ["공대 2학년", "인문대 1학년, 공대"],
    ["공과대학", "건축학과", "공대", "전 단과대학", "각 대학", "타대학", "재학생 인문대", "인문대ㆍ공대"],
    ["인문대", "신입생, 공대", "공대(인문대 포함)", "공대와 인문대", "야간, 공대"],
    ["공대", "복학, 인문대", "장애학우, 인문대", "교직이수, 사범대", "졸업예정, 인문대", "해당대학"],
    ["전자정보공과대학", "전정대"],
    ["인문사회과학대학", "인사대"],
    ["건축학과", "타학과", "각 학과", "공과대, 간호학과", "공과대학 건축학과", "화학과"],
    ["재학생", "복학생"],
  ];
  for (const [mine, ...others] of pairs)
    for (const other of others) {
      const rows = [on(`${mine} 수강신청`, 10), on(`${other} 수강신청`, 11)];
      assert.equal(folded(rows, [mine]), null, `${mine} ← ${other}`);
    }
  assert.equal(folded([on("3학년 수강신청", 10), on("1학년 수강신청(전 학년 가능)", 11)], ["3학년"]), null);
});

test("another grade or another college is folded", () => {
  const folds = (mine: string, other: string) =>
    assert.deepEqual(folded([on(`${mine} 수강신청`, 10), on(`${other} 수강신청`, 11)], [mine]), [`${other} 수강신청`]);
  folds("3, 4학년", "1, 2학년");
  folds("2~4학년(건축학과 5학년)", "1학년(신입생, 재학생)");
  folds("공대", "인문대");
  folds("공대 2학년", "인문대, 경영대 2학년");
});

test("another task in the same notice stays", () => {
  assert.equal(folded([on("1차 신청", 10), on("1차 서류제출, 가구원 동의", 17)], ["1차 신청"]), null);
});

test("the date column leads with the day a student has to act on", () => {
  const now = "2026-12-29T19:00";
  const col = (starts: string | null, ends: string, daily = false) => {
    const c = dueColumn(starts, ends, { daily, now });
    return [`${c.day} ${c.weekday}`, c.until, c.time];
  };
  assert.deepEqual(col("2027-02-18T10:00", "2027-02-18T15:00"), ["2.18 목", "", "10:00~15:00"]);
  assert.deepEqual(col("2027-02-24T10:00", "2027-02-26T15:00", true), ["2.24 수", "~2.26 금", "매일 10:00~15:00"]);
  assert.deepEqual(col("2027-01-04", "2027-01-10T17:00"), ["1.4 월", "~1.10 일", "17:00까지"]);
  assert.deepEqual(col("2027-01-07T10:00", "2027-03-31"), ["1.7 목", "~3.31 수", "10:00부터"]);
  assert.deepEqual(col("2027-01-19T11:00", "2027-01-22T16:00"), ["1.19 화", "~1.22 금", "1.19 11:00 ~ 1.22 16:00"]);
  // 이미 열린 기간과 끝만 아는 마감은 끝나는 날을 앞세운다
  assert.deepEqual(col("2026-11-24T09:00", "2027-01-07T18:00"), ["~1.7 목", "", "18:00까지"]);
  assert.deepEqual(col(null, "2027-01-04"), ["~1.4 월", "", ""]);
  assert.deepEqual(col("2027-02-10T00:00", "2027-02-26T23:59"), ["2.10 수", "~2.26 금", ""]);
});
