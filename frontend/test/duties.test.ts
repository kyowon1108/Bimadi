import assert from "node:assert/strict";
import { test } from "node:test";
import { splitDuties } from "@/features/notices/facts/duties";

const DUTIES = ["미납 시 제적", "발표는 2월", "현장 접수만 가능", "점심시간 접수 제외"];

test("접수를 막는 조건은 몇 줄이든 평소의 한 줄 앞에 보인다", () => {
  assert.deepEqual(splitDuties(DUTIES, [2, 3]), {
    shown: ["현장 접수만 가능", "점심시간 접수 제외", "미납 시 제적"],
    more: ["발표는 2월"],
  });
});

test("첫 줄이 막는 조건이면 되풀이하지 않는다", () => {
  assert.deepEqual(splitDuties(["현장 접수만 가능", "발표는 2월"], [0]), {
    shown: ["현장 접수만 가능"],
    more: ["발표는 2월"],
  });
});

test("막는 조건이 없거나 배포 전 응답이면 한 줄만 보인다", () => {
  for (const blocking of [[], undefined]) {
    assert.deepEqual(splitDuties(DUTIES, blocking), { shown: DUTIES.slice(0, 1), more: DUTIES.slice(1) });
  }
});

test("신청을 받지 않는 공지는 적힌 차례대로 모두 보인다", () => {
  assert.deepEqual(splitDuties(DUTIES, [2], false), { shown: DUTIES, more: [] });
});
