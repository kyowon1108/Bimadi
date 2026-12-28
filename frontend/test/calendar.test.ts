// 달력 칩의 이름. 표는 실제 공지를 읽어 붙었던 마감 이름과, 마감을 둘 이상 등록했을 때의 칩이다
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { toCalendarSavedItems } from "@/features/schedule/agendaData";
import type { BookmarkRecord } from "@/shared/api/types";
import { notice } from "./helpers";

function chips(title: string, labels: string[]): string[] {
  const deadlines = labels.map((label, i) => ({
    label, starts_at: "", ends_at: `2027-02-${10 + i}T15:00`, state: "open" as const,
  }));
  const saved: BookmarkRecord = {
    student_id: "s", notice_id: "n", is_registered: true, selected_deadline_label: labels[0],
    selected_starts_at: "", selected_ends_at: deadlines[0].ends_at, deadlines,
    memo: "", created_at: "2026-12-28T00:00:00Z", applied_at: "", state: "open",
    notice: notice({ id: "n", title, bookmarked: true }),
  };
  return toCalendarSavedItems([saved]).map((c) => c.label);
}

test("단과대학마다 갈린 수강신청은 누구의 날인지가 아니라 무슨 일인지로 보인다", () => {
  const days = [
    "인공지능융합, 공과, 인문사회과학, 경영대 2~4학년(건축학과 5학년) 수강신청",
    "전자정보공과, 자연과학, 정책법학, 참빛인재대 2~4학년(건축학과 5학년) 수강신청",
    "1학년(신입생, 재학생, 복학생) 수강신청",
    "전체 학생, 편입생, 타 학과 교과목 수강신청",
  ];
  assert.deepEqual(chips("2027학년도 1학기 수강신청 공고", days), Array(4).fill("수강신청 마감"));
});

test("실제 마감 이름마다 칩이 그대로다", () => {
  const table: Record<string, Record<string, string>> = JSON.parse(
    readFileSync(new URL("../../tests/fixtures/calendar_names.json", import.meta.url), "utf8"),
  );
  assert.equal(Object.values(table).flatMap(Object.keys).length, 145);
  for (const [title, names] of Object.entries(table)) {
    for (const [label, chip] of Object.entries(names)) {
      assert.equal(chips(title, [label, "다른 마감"])[0], chip, `${title}: ${label}`);
      assert.equal(chip.split("(").length, chip.split(")").length, `괄호가 끊겼다: ${chip}`);
    }
  }
});
