// 남은 날과 마감 글자(규격 R4, R5). 표는 규격과 같다.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { groupListNoticesByDate } from "@/app/list/dateGroups";
import { homeSections } from "@/features/notices/homeSections";
import { noticeDue, noticeFacts } from "@/features/notices/noticeFacts";
import { computeDdayFromToday } from "@/features/schedule/agendaData";
import { deadlineStatus, dueLabel, dueText } from "@/shared/lib/format";
import { deadline, due, notice } from "./helpers";

const NOW = "2026-12-28T12:50";

test("today with an hour says the hour", () => {
  assert.equal(dueLabel("2026-12-28T14:00", NOW), "오늘 14:00");
  assert.equal(dueLabel("2026-12-28", NOW), "오늘");
  assert.equal(dueLabel("2026-12-28T23:59", NOW), "오늘");
  assert.equal(dueLabel("2026-12-29T15:00", NOW), "내일 15:00");
  assert.equal(dueLabel("2026-12-29", NOW), "내일");
  assert.equal(dueLabel("2026-12-30T16:00", NOW), "D-2");
  assert.equal(dueLabel("2027-01-07T18:00", NOW), "D-10");
});

test("after the hour it is closed", () => {
  assert.equal(dueLabel("2026-12-28T14:00", "2026-12-28T14:00"), "오늘 14:00");
  assert.equal(dueLabel("2026-12-28T14:00", "2026-12-28T14:01"), "마감");
  assert.equal(dueLabel("2026-12-27", "2026-12-28T00:00"), "마감");
  assert.equal(dueLabel("2026-12-28", "2026-12-28T23:59"), "오늘");
});

test("where the date stands next to it only the day is said", () => {
  assert.equal(dueLabel("2026-12-28T14:00", NOW, { time: false }), "오늘");
  assert.equal(dueLabel("2026-12-29T15:00", NOW, { time: false }), "내일");
});

test("nothing is said without a date", () => {
  assert.equal(dueLabel("", NOW), "");
  assert.equal(dueLabel(null, NOW), "");
  assert.equal(noticeDue(notice(), NOW).text, "");
  assert.equal(noticeDue(due("2026-12-28T14:00", { analysis_source: "pending" }), NOW).text, "");
});

test("a card counts from its deadline not from the number the server sent", () => {
  // 어제 받은 목록이다. 서버는 내일(1)이라고 했지만 자정이 지났다
  const stale = due("2026-12-29T15:00", { dday: 1 });
  assert.deepEqual(noticeDue(stale, "2026-12-29T00:05"), { text: "오늘 15:00", urgent: true, days: 0, closed: false });
  assert.equal(noticeDue(stale, "2026-12-29T15:01").text, "마감");
  assert.equal(noticeDue(due("2027-01-07T18:00", { dday: 99 }), NOW).text, "D-10");
  assert.equal(noticeDue(due("2027-01-07T18:00"), NOW).urgent, false);
  assert.equal(noticeDue(due("2026-12-31"), NOW).urgent, true);
});

test("a closed notice is closed whatever day is left", () => {
  assert.equal(noticeDue(due("2027-01-07T18:00", { is_closed: true }), NOW).text, "마감");
});

test("a passed deadline is not counted while the server has another one to pick", () => {
  const more = due("2026-12-28T12:00", { open_deadline_count: 2, deadline_count: 2 });
  assert.equal(noticeDue(more, NOW).text, "");
  assert.equal(noticeDue(more, "2026-12-28T11:00").text, "오늘 12:00");
});

test("the card and the group count the same day", () => {
  const stale = due("2026-12-29", { dday: 1 });
  assert.equal(noticeDue(stale, "2026-12-29T00:05").text, "오늘");
  const [group] = groupListNoticesByDate([stale], [stale], "2026-12-29");
  assert.equal(group.label, "오늘");
  assert.equal(group.dday, noticeDue(stale, "2026-12-29T00:05").days);
  // 일정도 같은 셈이다
  assert.deepEqual(computeDdayFromToday("2026-12-29", "2026-12-29"), { dday: 0, isClosed: false });
  assert.equal(computeDdayFromToday("2027-01-07T18:00", "2026-12-28").dday, deadlineStatus("2027-01-07T18:00", NOW).dday);
});

test("this weeks shelf holds what the cards call within seven days", () => {
  const all = [
    due("2026-12-28T14:00", { id: "a", title: "오늘 끝나는 공지 하나", dday: 5 }),
    due("2027-01-04", { id: "b", title: "이레 뒤에 끝나는 공지", dday: 0 }),
    due("2027-01-05", { id: "c", title: "여드레 뒤에 끝나는 공지", dday: 0 }),
    due("2026-12-28T12:00", { id: "d", title: "방금 시각이 지난 공지", dday: 0 }),
  ];
  const { soon } = homeSections(all, NOW);
  assert.deepEqual(soon.map((n) => n.id).sort(), ["a", "b"]);
});

test("notices already in my tasks leave the home shelves and let the next notice in", () => {
  const ending = Array.from({ length: 13 }, (_, idx) =>
    due("2026-12-30T18:00", {
      id: `s${idx + 1}`,
      title: `마감 임박 공지 ${idx + 1}호`,
      dday: idx,
      posted_at: `2026-12-${String(28 - Math.min(idx, 20)).padStart(2, "0")}`,
    }),
  );
  const fresh = Array.from({ length: 7 }, (_, idx) =>
    notice({
      id: `n${idx + 1}`,
      title: `새로 올라온 안내 ${idx + 1}호`,
      posted_at: `2026-12-${String(28 - idx).padStart(2, "0")}`,
    }),
  );
  const crossPosted = notice({
    id: "n1-copy",
    title: "[학사팀] 새로 올라온 안내 1호",
    posted_at: "2026-12-28",
  });
  const todo = [
    { saved_ids: ["s2"], notice: null },
    { saved_ids: [], notice: fresh[0] },
  ];

  const { soon, latest } = homeSections([...ending, ...fresh, crossPosted], NOW, todo);
  assert.equal(soon.length, 12);
  assert.equal(soon.some((n) => n.id === "s2"), false);
  assert.equal(soon.at(-1)?.id, "s13");

  assert.equal(latest.length, 6);
  assert.equal(latest.some((n) => n.id === "n1" || n.id === "n1-copy"), false);
  assert.equal(latest.some((n) => n.id === "n7"), true);
});

test("the screen and the server write a deadline the same way", () => {
  const rows: { starts_at: string; ends_at: string; now: string; text: string }[] = JSON.parse(
    readFileSync(new URL("../../tests/fixtures/due_text.json", import.meta.url), "utf8"),
  );
  assert.ok(rows.length >= 6, "표가 비었다");
  for (const row of rows) {
    assert.equal(dueText(row.starts_at, row.ends_at, row.now), row.text, JSON.stringify(row));
    // 카드의 마감 칸도 같은 글자다
    const one = notice({
      primary_deadline: deadline(row.ends_at, row.starts_at || null),
      deadline_count: 1,
      open_deadline_count: 1,
    });
    assert.equal(noticeFacts(one, row.now).due, row.text, JSON.stringify(row));
  }
});
