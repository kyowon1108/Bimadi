// 일정 창, 원문 주소, 찜한 공지 탭과 상태 글자
import assert from "node:assert/strict";
import { test } from "node:test";
import { hasSeparateApplyUrl } from "@/features/notices/detail/detailHelpers";
import {
  buildPickerChoices,
  hasPickerSelectionChanged,
  hasRemovableRegistration,
  resolveInitialPickerKeys,
} from "@/features/notices/schedulePickerModel";
import {
  parseSavedTab,
  registeredRowStatus,
  splitSavedNotices,
} from "@/features/saved/savedGrouping";
import type { BookmarkRecord, NoticeDetail } from "@/shared/api/types";
import { deadline, due, notice } from "./helpers";

const NOW = "2026-12-28T12:50";

function detailOf(over: Partial<NoticeDetail> = {}): NoticeDetail {
  const base = notice();
  return {
    ...base,
    apply_method: "",
    apply_url: "",
    body_text: "",
    eligibility: { summary_text: "", programs: [], duties: [] },
    deadlines: [],
    attachments: [],
    images: [],
    merged_sources: [],
    detail_fetched: true,
    ...over,
  };
}

function bookmarkOf(over: Partial<BookmarkRecord> = {}): BookmarkRecord {
  const baseNotice = over.notice ?? due("2027-01-02T18:00");
  return {
    student_id: "stu-1",
    notice_id: baseNotice.id,
    is_registered: false,
    selected_deadline_label: "",
    selected_starts_at: "",
    selected_ends_at: "",
    deadlines: [],
    memo: "",
    created_at: "2026-12-28T01:00:00Z",
    applied_at: "",
    state: "open",
    notice: { ...baseNotice, bookmarked: true },
    ...over,
  };
}

test("picker excludes past uncompleted deadlines and keeps completed ones locked", () => {
  const pastUncompleted = deadline("2026-12-14", "2026-12-01", "성적우수");
  const pastDone = deadline("2026-12-20T18:00", "2026-12-10", "사전 신청");
  const openOne = deadline("2027-01-07T18:00", "2026-11-24T09:00", "1차 신청");
  const openTwo = deadline("2027-01-14T18:00", "2026-11-24T09:00", "서류 제출");
  const eventOnly = { ...deadline("2027-01-20", null, "발표"), kind: "result" as const, is_actionable: false };

  const detail = detailOf({
    deadlines: [pastUncompleted, pastDone, openTwo, openOne, eventOnly],
  });

  // 처음 등록: 지난 마감과 발표는 빠지고 열린 신청 마감만 시간 순으로 나온다
  const freshChoices = buildPickerChoices(detail, null, NOW);
  assert.deepEqual(
    freshChoices.map((c) => c.deadline.label),
    ["1차 신청", "서류 제출"],
  );
  assert.deepEqual(resolveInitialPickerKeys("create", freshChoices), []);

  // 마감이 하나뿐인 처음 등록은 그 하나가 미리 체크된다
  const singleDetail = detailOf({ deadlines: [openOne] });
  const singleChoices = buildPickerChoices(singleDetail, null, NOW);
  assert.equal(singleChoices.length, 1);
  assert.deepEqual(resolveInitialPickerKeys("create", singleChoices), [singleChoices[0].key]);

  // 수정: 끝낸 마감은 지났어도 남고, 새로 고를 수 있는 것만 초기 체크에 들어간다
  const record = bookmarkOf({
    is_registered: true,
    deadlines: [
      { label: "사전 신청", ends_at: "2026-12-20T18:00", done_at: "2026-12-18T05:00:00Z" },
      { label: "1차 신청", ends_at: "2027-01-07T18:00", done_at: "" },
    ],
  });
  const editChoices = buildPickerChoices(detail, record, NOW);
  assert.deepEqual(
    editChoices.map((c) => [c.deadline.label, Boolean(c.doneAt), c.registered]),
    [
      ["사전 신청", true, true],
      ["1차 신청", false, true],
      ["서류 제출", false, false],
    ],
  );
  const initEditKeys = resolveInitialPickerKeys("edit", editChoices);
  assert.deepEqual(initEditKeys, [editChoices[1].key]);
  assert.equal(hasPickerSelectionChanged(initEditKeys, [editChoices[1].key]), false);
  assert.equal(
    hasPickerSelectionChanged(initEditKeys, [editChoices[1].key, editChoices[2].key]),
    true,
  );
  assert.equal(hasRemovableRegistration(record), true);
});

test("a notice with a passed registered deadline can add the next open round in edit mode", () => {
  const round1 = deadline("2026-12-20T18:00", null, "1차 모집");
  const round2 = deadline("2027-01-15T18:00", null, "2차 모집");
  const detail = detailOf({ deadlines: [round1, round2] });
  const record = bookmarkOf({
    is_registered: true,
    deadlines: [{ label: "1차 모집", ends_at: "2026-12-20T18:00", done_at: "" }],
  });

  const choices = buildPickerChoices(detail, record, NOW);
  assert.deepEqual(
    choices.map((c) => c.deadline.label),
    ["2차 모집"],
  );
  const initKeys = resolveInitialPickerKeys("edit", choices);
  assert.deepEqual(initKeys, []);
  assert.equal(hasPickerSelectionChanged(initKeys, [choices[0].key]), true);
  assert.equal(hasRemovableRegistration(record), true);
});

test("separate apply url is recognized only when open and distinct from source url", () => {
  const src = "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&bid=1";
  assert.equal(hasSeparateApplyUrl({ is_closed: false, source_url: src, apply_url: "" }), false);
  assert.equal(hasSeparateApplyUrl({ is_closed: false, source_url: src, apply_url: src }), false);
  assert.equal(
    hasSeparateApplyUrl({ is_closed: false, source_url: src, apply_url: "https://www.kosaf.go.kr" }),
    true,
  );
  assert.equal(
    hasSeparateApplyUrl({ is_closed: true, source_url: src, apply_url: "https://www.kosaf.go.kr" }),
    false,
  );
});

test("saved notices split into active and past by notice.is_closed", () => {
  assert.equal(parseSavedTab(null), "open");
  assert.equal(parseSavedTab("open"), "open");
  assert.equal(parseSavedTab("applied"), "open");
  assert.equal(parseSavedTab("past"), "past");

  const activeSavedOnly = bookmarkOf({
    notice_id: "a1",
    notice: due("2027-01-10", { id: "a1", is_closed: false }),
  });
  const activeDone = bookmarkOf({
    notice_id: "a2",
    is_registered: true,
    applied_at: "2026-12-28T03:00:00Z",
    deadlines: [{ label: "신청", ends_at: "2027-01-05", done_at: "2026-12-28T03:00:00Z" }],
    notice: due("2027-01-05", { id: "a2", is_closed: false }),
  });
  const closedDone = bookmarkOf({
    notice_id: "p1",
    is_registered: true,
    applied_at: "2026-12-10T03:00:00Z",
    deadlines: [{ label: "신청", ends_at: "2026-12-15", done_at: "2026-12-10T03:00:00Z" }],
    notice: due("2026-12-15", { id: "p1", is_closed: true }),
  });

  const { active, past } = splitSavedNotices([closedDone, activeSavedOnly, activeDone], NOW);
  assert.deepEqual(
    active.map((b) => b.notice_id),
    ["a2", "a1"],
  );
  assert.deepEqual(
    past.map((b) => b.notice_id),
    ["p1"],
  );
});

test("registered saved row shows next due day or M.D 완료, never 신청 완료", () => {
  const savedOnly = bookmarkOf({ is_registered: false, deadlines: [] });
  assert.equal(registeredRowStatus(savedOnly, NOW), null);

  const upcomingOne = bookmarkOf({
    is_registered: true,
    deadlines: [{ label: "신청", ends_at: "2027-01-02T18:00", done_at: "" }],
    notice: due("2027-01-02T18:00"),
  });
  assert.deepEqual(registeredRowStatus(upcomingOne, NOW), {
    text: "D-5",
    urgent: false,
    done: false,
  });

  // 첫 마감은 끝냈지만 둘째 마감이 남아 있으면 다음 마감의 남은 날을 보인다
  const stepOneDoneStepTwoOpen = bookmarkOf({
    is_registered: true,
    applied_at: "2026-12-28T03:00:00Z",
    deadlines: [
      { label: "1차 신청", ends_at: "2027-01-02T18:00", done_at: "2026-12-28T03:00:00Z" },
      { label: "서류 제출", ends_at: "2027-01-14T18:00", done_at: "" },
    ],
    notice: due("2027-01-02T18:00"),
  });
  assert.deepEqual(registeredRowStatus(stepOneDoneStepTwoOpen, NOW), {
    text: "D-17",
    urgent: false,
    done: false,
  });

  // 등록한 마감을 모두 끝냈으면 `12.28 완료`로 보인다
  const allDone = bookmarkOf({
    is_registered: true,
    applied_at: "2026-12-28T03:00:00Z",
    deadlines: [
      { label: "1차 신청", ends_at: "2027-01-02T18:00", done_at: "2026-12-28T03:00:00Z" },
    ],
    notice: due("2027-01-02T18:00"),
  });
  assert.deepEqual(registeredRowStatus(allDone, NOW), {
    text: "12.28 완료",
    urgent: false,
    done: true,
  });
});
