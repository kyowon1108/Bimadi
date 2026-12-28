// 일정 통합 목록, 달력, 할 일 상세(A + A2)의 순수 계산 시험
import assert from "node:assert/strict";
import { test } from "node:test";
import { buildDayNoticeEntries, parseScheduleTab, toCalendarSavedItems } from "@/features/schedule/agendaData";
import { isLongSavedDeadline, resolveSavedBarStart } from "@/features/schedule/barLanes";
import { isHiddenAcademicEvent, isListExcludedAcademicEvent } from "@/features/schedule/lanes";
import { buildScheduleStream } from "@/features/schedule/scheduleStream";
import { buildTaskPageModel, extractTaskNoticeSections } from "@/features/term/taskPageData";
import {
  canCheckStep, doneDay, doneSteps, listTaskDue, mineNow,
  stepActionDoor, stepCheckLabel, stepDate, stepDue, taskDay, taskGuideLink, taskPeriod, taskSlotDate,
} from "@/features/term/termText";
import type { BookmarkRecord, NoticeDetail, TermStep, TermTask, TermView } from "@/shared/api/types";
import { deadline, notice, period, upcoming } from "./helpers";

const NOW = "2026-12-28T15:00";
const DONE = { done_at: "2026-12-21T02:00:00+00:00" };
const OPEN_FIRST = period({ starts_at: "2026-11-24T09:00", ends_at: "2027-01-07T18:00", notice_id: "53720" });
const OPEN_PAPERS = period({ starts_at: "2026-11-24T09:00", ends_at: "2027-01-14T18:00", notice_id: "53720" });
const LATER_ONE_DAY = period({ starts_at: "2027-02-18T10:00", ends_at: "2027-02-18T15:00" });
const TUITION_SPAN = period({ starts_at: "2027-02-15", ends_at: "2027-02-26", notice_id: "" });

function step(title: string, over: Partial<TermStep> = {}): TermStep {
  return { title, when: null, when_text: "", klas: "", url: "", done_at: "", ended_at: "", waits: false, news: null, past: [], ...over };
}

function task(steps: TermStep[], current: number, over: Partial<TermTask> = {}): TermTask {
  return {
    key: "tuition/national:2027-1", kind: "guide", standing: "now", title: "국가장학금", mascot: "money-1",
    steps, current, needs_answer: false, is_mine: false, next: null, notice: null, saved_ids: [], bell: null, coming: null,
    ...over,
  };
}

function detailOf(over: Partial<NoticeDetail> = {}): NoticeDetail {
  const base = notice({ id: "av1", title: "[현대자동차그룹 자율주행챌린지 2027] 참가자 모집", source_url: "https://kw.ac.kr/av1" });
  return {
    ...base, apply_method: "", apply_url: "", body_text: "",
    eligibility: { summary_text: "", programs: [], duties: [], details: [], glance: [] },
    deadlines: [], attachments: [], images: [], merged_sources: [], detail_fetched: true, ...over,
  };
}

test("열린 일은 마감까지 남은 날과 시작이 포함된 날짜를 적고, 사흘 안이면 빨강이다", () => {
  const found = task([step("1차 신청", { when: OPEN_FIRST }), step("가구원 동의", { when: OPEN_PAPERS })], 0);
  assert.deepEqual(taskDay(found, NOW), { text: "D-10", urgent: false });
  assert.deepEqual(listTaskDue(found, NOW), { text: "D-10", urgent: false });
  assert.deepEqual(taskDay(found, "2027-01-05T09:00"), { text: "D-2", urgent: true });
  assert.equal(taskSlotDate(found, NOW), "2027-01-07");
  assert.deepEqual(stepDue(found.steps[0], NOW), { text: "D-10", urgent: false });
  assert.equal(stepDate(found.steps[0], NOW), "11.24 ~ 1.7 (목) 18:00");
  const feb = step("신청", { when: period({ starts_at: "2027-02-01", ends_at: "2027-02-09" }) });
  assert.equal(stepDate(feb, "2027-02-03T10:00"), "2.1 ~ 2.9 (화)");
  assert.equal(stepDate(step("신청", { when: period({ starts_at: "", ends_at: "2027-01-29T18:00" }) }), NOW), "1.29 (금) 18:00");
});

test("아직 안 열린 일은 시작 날에 서고 시작까지 남은 날을 함께 적는다", () => {
  const waiting = { standing: "waiting" } as const;
  const tuition = task([step("등록금 납부", { when: TUITION_SPAN, klas: "bill" })], 0, {
    ...waiting, key: "tuition/pay:2027-1", title: "등록금 납부", next: TUITION_SPAN,
  });
  assert.equal(taskSlotDate(tuition, NOW), "2027-02-15");
  assert.deepEqual(listTaskDue(tuition, NOW), { text: "D-49", urgent: false });
  assert.deepEqual(stepDue(tuition.steps[0], NOW), { text: "D-49", urgent: false });
  assert.equal(stepDate(tuition.steps[0], NOW), "2.15 ~ 2.26 (금)");
  assert.equal(canCheckStep(tuition, tuition.steps[0], NOW), false);
  const enroll = task([step("2~4학년 신청", { when: LATER_ONE_DAY })], 0, waiting);
  assert.equal(stepDate(enroll.steps[0], NOW), "2.18 (목) 10:00~15:00");
});

test("단과대학별로 갈린 날은 한 날만 남을 때까지 모두 적는다", () => {
  const split = period({
    starts_at: "2027-02-18T10:00",
    ends_at: "2027-02-19T15:00",
    parts: [
      { name: "공과대학", starts_at: "2027-02-18T10:00", ends_at: "2027-02-18T15:00" },
      { name: "전자정보공과대학", starts_at: "2027-02-19T10:00", ends_at: "2027-02-19T15:00" },
    ],
  });
  const enroll = task([step("2~4학년 신청", { when: split })], 0, { standing: "waiting" });
  assert.equal(taskDay(enroll, NOW).text, "2.18, 2.19 단과대학별");
  assert.equal(stepDate(enroll.steps[0], "2027-02-18T11:00"), "2.18, 2.19 단과대학별");
  assert.deepEqual(taskPeriod(enroll, NOW), { start: "2027-02-18", end: "2027-02-19" });
  assert.equal(stepDate(enroll.steps[0], "2027-02-18T16:00"), "2.19 (금) 10:00~15:00");
});

test("하러 가는 버튼(신청하러 가기·공지 보기·KLAS)과 완료 줄 이름, 가이드 줄을 만든다", () => {
  assert.equal(stepCheckLabel("1차 신청"), "1차 신청 완료");
  assert.deepEqual(stepActionDoor(step("1차 신청", { url: "https://www.kosaf.go.kr" }), "53720"), {
    kind: "external", url: "https://www.kosaf.go.kr", label: "신청하러 가기",
  });
  assert.deepEqual(stepActionDoor(step("등록금 납부", { klas: "bill" }), null), {
    kind: "klas", klasId: "bill", path: "학사 서비스 > 등록관리 > 등록금 고지서출력", label: "KLAS 메뉴 위치 보기",
  });
  assert.deepEqual(stepActionDoor(step("신청"), "av1"), { kind: "notice", noticeId: "av1", label: "공지 보기" });
  assert.deepEqual(
    taskGuideLink(task([step("등록금 납부")], 0, { key: "tuition/pay:2027-1", title: "등록금 납부" })),
    { label: "등록금 가이드", href: "/theme/?id=tuition&case=pay" },
  );
});

test("공지가 붙은 할 일(일반 공지와 학교 일)에서 6~9번이 차례대로 나오고 원문 인용은 없다", () => {
  const rich = detailOf({
    id: "53720",
    apply_url: "https://www.kosaf.go.kr",
    apply_method: "3. 신청방법 : 신청서 작성 → 온라인 제출 → 가구원 동의",
    eligibility: {
      summary_text: "",
      programs: [
        { name: "1유형", benefit_text: "", conditions: [], exceptions: [] },
        { name: "다자녀", benefit_text: "", conditions: [], exceptions: [] },
      ],
      duties: [],
      details: [
        {
          slot: "paper",
          items: [
            { text: "가족관계증명서", program: "" },
            { text: "혼인관계증명서", program: "다자녀" },
            { text: "재학증명서", program: "1유형" },
            { text: "소득증빙서류", program: "" },
            { text: "기초수급자증명서", program: "" },
            { text: "차상위계층확인서", program: "" },
          ],
        },
        {
          slot: "where",
          items: [
            { text: "한국장학재단 홈페이지", program: "" },
            { text: "모바일 앱", program: "" },
            { text: "학생복지팀 방문", program: "" },
          ],
        },
      ],
    },
    deadlines: [
      deadline("2027-01-07T18:00", "2026-11-24T09:00", "1차 신청"),
      { ...deadline("2026-12-10", null, "지난 설명회"), is_actionable: false, kind: "event", evidence_quote: "12월 10일 설명회" },
      { ...deadline("2027-02-05", null, "서류 심사"), is_actionable: false, kind: "result", evidence_quote: "원문 인용 숨김" },
      { ...deadline("2027-02-20", "2027-02-18", "본선 대회"), is_actionable: false, kind: "event", evidence_quote: "2.18~2.20" },
      { ...deadline("2027-03-02", null, "최종 발표"), is_actionable: false, kind: "result" },
      { ...deadline("2027-03-15", null, "시상식"), is_actionable: false, kind: "event" },
    ],
  });

  const national = task([step("1차 신청", { when: OPEN_FIRST, url: "https://www.kosaf.go.kr" })], 0, {
    notice: notice({ id: "53720", title: "국가장학금 1차 신청 안내" }),
  });
  const model = buildTaskPageModel({ task: national, detail: rich, now: NOW });
  assert.deepEqual(model.sections.map((s) => s.title), ["신청 방법", "제출 서류", "접수처", "이후 일정"]);
  assert.equal(model.door?.label, "신청하러 가기");
  assert.equal(model.showNoticeRow, true);

  const [method, paper, where, later] = model.sections;
  assert(method.kind === "method" && method.numbered === true);
  assert.deepEqual(method.lines, ["신청서 작성", "온라인 제출", "가구원 동의"]);
  assert(paper.kind === "paper" && paper.visible.length === 4 && paper.moreCount === 2);
  assert.equal(paper.visible[0].programLabel, "");
  assert.equal(paper.visible[1].programLabel, "다자녀");
  assert(where.kind === "where" && where.items.length === 2);
  assert(later.kind === "later" && later.rows.length === 3);
  assert.deepEqual(later.rows.map((r) => r.name), ["서류 심사", "본선 대회", "최종 발표"]);
  assert.equal("evidence_quote" in later.rows[0], false);

  const singleMethod = extractTaskNoticeSections(detailOf({ apply_method: "구글폼 온라인 제출" }), NOW);
  assert.equal(singleMethod.length, 1);
  assert(singleMethod[0].kind === "method" && singleMethod[0].numbered === false);
});

test("값이 없는 칸은 제목째 빠지고, 공지를 받지 못해도 버튼과 완료·마감 수정이 그대로 된다", () => {
  const emptySections = extractTaskNoticeSections(
    detailOf({
      apply_method: "원문 참조",
      eligibility: { summary_text: "", programs: [], duties: [], details: [{ slot: "paper", items: [{ text: "없음", program: "" }] }] },
      deadlines: [deadline("2027-01-29T18:00")],
    }),
    NOW,
  );
  assert.deepEqual(emptySections, []);

  const avSummary = notice({ id: "av1", title: "[현대자동차그룹 자율주행챌린지 2027] 참가자 모집", open_deadline_count: 1, bookmarked: true });
  const avTask = task([step("신청", { when: period({ starts_at: "2026-12-20", ends_at: "2027-01-29", notice_id: "av1" }) })], 0, {
    key: "notice:av1", kind: "notice", title: avSummary.title, notice: avSummary, saved_ids: ["av1"], is_mine: true,
  });
  const saved: BookmarkRecord = {
    student_id: "s1", notice_id: "av1", is_registered: true, selected_deadline_label: "신청", selected_ends_at: "2027-01-29",
    deadlines: [{ label: "신청", ends_at: "2027-01-29", state: "open" }], memo: "", created_at: "2026-12-28T00:00:00Z",
    applied_at: "", state: "open", notice: avSummary,
  };
  // 공지 상세 요청이 실패했거나 아직 오지 않아 detail이 null인 상태
  const fallback = buildTaskPageModel({ task: avTask, detail: null, bookmarks: [saved], now: NOW });
  assert.deepEqual(fallback.door, { kind: "notice", noticeId: "av1", label: "공지 보기" });
  assert.equal(fallback.showNoticeRow, false);
  assert.deepEqual(fallback.checkableSteps.map((s) => s.title), ["신청"]);
  assert.equal(fallback.canEditSaved, true);
  assert.deepEqual(fallback.sections, []);
});

test("통합 목록은 확인 필요 → 진행 중 → 달별 날짜순 → 예정 공지 → 완료 차례로 섞고 같은 일을 합친다", () => {
  assert.equal(isHiddenAcademicEvent("신입생 수강신청", { enrollment: "enrolled", grade: 1 }), true);
  assert.equal(isListExcludedAcademicEvent("수업일수 1/4선"), true);

  const pastUnanswered = task([step("서류 제출", { ended_at: "2026-12-20T18:00" })], 0, {
    key: "notice:past1", kind: "notice", title: "지난 장학금", needs_answer: true, is_mine: true,
  });
  const m1 = task([step("1차 신청", { when: OPEN_FIRST })], 0, { is_mine: true });
  const m2 = task([step("신청", { when: period({ starts_at: "2026-12-20", ends_at: "2027-01-07T23:59" }) })], 0, {
    key: "notice:n2", kind: "notice", title: "같은 날 마감 공모전", is_mine: true,
  });
  const m3 = task([step("신청", { when: period({ starts_at: "2027-02-03", ends_at: "2027-02-10" }) })], 0, {
    key: "notice:n3", kind: "notice", standing: "waiting", title: "2월 대외활동", is_mine: true,
    next: period({ starts_at: "2027-02-03", ends_at: "2027-02-10" }),
  });
  const tuition = task([step("등록금 납부", { when: TUITION_SPAN, klas: "bill" })], 0, {
    key: "tuition/pay:2027-1", standing: "waiting", title: "등록금 납부", next: TUITION_SPAN,
  });
  const enroll = task([step("2~4학년 신청", { when: LATER_ONE_DAY })], 0, {
    key: "enroll/apply:2027-1", standing: "waiting", title: "수강신청", next: LATER_ONE_DAY,
  });
  const comingTasks = [1, 2, 3].map((n) =>
    task([], -1, {
      key: `coming:w${n}`, kind: "coming", standing: "waiting", title: `예정 공지 ${n}`,
      is_mine: true, coming: upcoming({ id: `w${n}`, name: `예정 공지 ${n}`, when: "1월 하순" }),
    }),
  );
  const doneTask = task([step("신청", DONE)], -1, { key: "notice:done1", kind: "notice", standing: "finished", title: "끝낸 공모전", is_mine: true });
  const view: TermView = {
    term: { id: "2027-1", title: "2027년 1학기", ends_on: "2027-04-30" },
    total: 9, done: 1, now: [pastUnanswered, m1, m2], waiting: [m3, tuition, enroll, ...comingTasks], finished: [doneTask],
  };

  const stream = buildScheduleStream({
    view, student: { enrollment: "enrolled", grade: 3 }, now: NOW,
    academic: [
      { title: "동계 계절수업", start: "2026-12-22", end: "2027-01-14" },
      { title: "다전공 신청 기간", start: "2027-01-07", end: "2027-01-12" },
      { title: "2027학년도 1학기 등록", start: "2027-02-15", end: "2027-02-26" },
      { title: "2027학년도 1학기 수강신청", start: "2027-02-18", end: "2027-02-23" },
      { title: "신입생 수강신청", start: "2027-02-25", end: "2027-02-25" },
      { title: "수업일수 1/4선", start: "2027-03-26", end: "2027-03-26" },
    ],
  });
  assert.deepEqual(stream.needsAnswer.map((t) => t.key), ["notice:past1"]);
  assert.deepEqual(stream.ongoing.map((e) => e.title), ["동계 계절수업"]);
  assert.deepEqual(stream.months[0].days.map((d) => d.day), ["2027-01-07"]);
  assert.equal(stream.months[0].days[0].items.length, 3);
  assert.deepEqual(stream.months[1].days.map((d) => d.day), ["2027-02-03", "2027-02-15", "2027-02-18"]);
  assert.equal(stream.upcoming.length, 3);
  assert.equal(stream.finished.length, 1);

  const guest = buildScheduleStream({
    view: { term: view.term, total: 2, done: 0, now: [], waiting: [tuition, enroll], finished: [] },
    academic: [{ title: "개강", start: "2027-03-02", end: "2027-03-02" }], now: NOW,
  });
  assert.equal(guest.isEmpty, false);
  assert.equal(guest.upcoming.length, 0);
});

test("달력 막대와 날짜 누르기, 끝낸 날, 홈 내 할 일 필터", () => {
  const multiSameDay: BookmarkRecord = {
    student_id: "s1", notice_id: "m1", is_registered: true, selected_deadline_label: "육군",
    selected_starts_at: "2026-11-24T09:00", selected_ends_at: "2027-01-07T18:00",
    deadlines: [
      { label: "육군", starts_at: "2026-11-24T09:00", ends_at: "2027-01-07T18:00", state: "open" },
      { label: "공군", starts_at: "2026-11-24T09:00", ends_at: "2027-01-07T18:00", state: "open" },
    ],
    memo: "", created_at: "2026-12-28T00:00:00Z", applied_at: "", state: "open",
    notice: notice({ id: "m1", title: "2027년 병역 모집 안내", bookmarked: true }),
  };
  assert.equal(isLongSavedDeadline("2026-11-24", "2026-11-20", "2027-01-07"), true);
  assert.equal(resolveSavedBarStart("2026-11-24", "2026-11-20", "2027-01-07"), "2027-01-07");
  assert.equal(toCalendarSavedItems([multiSameDay]).length, 1);
  assert.deepEqual(
    buildDayNoticeEntries([multiSameDay], "2027-01-07", "2026-12-28").map((e) => e.deadlineLabel),
    ["공군", "육군"],
  );
  assert.equal(parseScheduleTab(new URLSearchParams("view=calendar")), "calendar");
  assert.equal(parseScheduleTab(new URLSearchParams("task=coming:w1")), "saved");
  const all = task([step("신청", DONE), step("확인", { done_at: "2026-12-28T16:30:00+00:00" })], -1, { standing: "finished" });
  assert.equal(taskDay(all, NOW).text, "12.29");
  assert.deepEqual(doneSteps(all).map((s) => s.title), ["확인", "신청"]);
  assert.equal(doneDay(""), "");
  assert.deepEqual(mineNow([task([step("납부")], 0, { key: "u" }), task([step("신청")], 0, { key: "a", is_mine: true })]).map((t) => t.key), ["a"]);
});

test("검토 지적 회귀: 확인 필요·완료·구독 알림 끄기·병합·목록 제외·콜론 마감 이름", () => {
  // 1. 공지가 이미 붙어 있어도 실제로 구독 중이면 알림 끄기 줄을 숨기지 않는다
  const tuitionWithNotice = task([step("등록금 납부", { when: TUITION_SPAN, klas: "bill" })], 0, {
    key: "tuition/pay:2027-1",
    standing: "waiting",
    title: "등록금 납부",
    notice: notice({ id: "t-real", title: "2027학년도 1학기 등록금 납부 안내" }),
    is_mine: true,
    is_followed: true,
  });
  const followedModel = buildTaskPageModel({ task: tuitionWithNotice, now: NOW });
  assert.equal(followedModel.needsAnnouncementAlert, true);

  const tuitionNotFollowed = { ...tuitionWithNotice, is_followed: false, is_mine: false };
  assert.equal(buildTaskPageModel({ task: tuitionNotFollowed, now: NOW }).needsAnnouncementAlert, false);

  // 2. 확인 필요 상태이고 별도 신청 주소가 없는 공지도 하단 공지 보기 줄을 둔다
  const needsAnswerNoUrl = task(
    [step("신청", { ended_at: "2026-12-20T18:00" })],
    0,
    {
      key: "notice:p1",
      kind: "notice",
      standing: "now",
      title: "마감 지난 공모전",
      needs_answer: true,
      notice: notice({ id: "p1", title: "마감 지난 공모전", is_closed: true }),
      saved_ids: ["p1"],
      is_mine: true,
    },
  );
  const answerModel = buildTaskPageModel({ task: needsAnswerNoUrl, now: NOW });
  assert.equal(answerModel.door?.kind, "notice");
  assert.equal(answerModel.showNoticeRow, true);

  // 4. 등록(재학생), 수강신청(재학생), 수강신청(2~4학년)도 같은 학기 할 일과 합친다
  const tuitionTask = task([step("등록금 납부", { when: TUITION_SPAN, klas: "bill" })], 0, {
    key: "tuition/pay:2027-1",
    standing: "waiting",
    title: "등록금 납부",
    next: TUITION_SPAN,
  });
  const enrollTask = task([step("2~4학년 신청", { when: LATER_ONE_DAY })], 0, {
    key: "enroll/apply:2027-1",
    standing: "waiting",
    title: "수강신청",
    next: LATER_ONE_DAY,
  });
  const mergedStream = buildScheduleStream({
    view: {
      term: { id: "2027-1", title: "2027년 1학기", ends_on: "2027-04-30" },
      total: 2,
      done: 0,
      now: [],
      waiting: [tuitionTask, enrollTask],
      finished: [],
    },
    student: { enrollment: "enrolled", grade: 3 },
    now: NOW,
    academic: [
      { title: "2027학년도 1학기 등록(재학생)", start: "2027-02-15", end: "2027-02-26" },
      { title: "2027학년도 1학기 수강신청(재학생)", start: "2027-02-18", end: "2027-02-18" },
      { title: "2027학년도 1학기 수강신청(2~4학년)", start: "2027-02-18", end: "2027-02-18" },
    ],
  });
  const mergedAcademicTitles = mergedStream.months
    .flatMap((m) => m.days)
    .flatMap((d) => d.items)
    .filter((i) => i.kind === "academic")
    .map((i) => i.item.title);
  assert.deepEqual(mergedAcademicTitles, []);

  // 5. 끝낸 할 일에는 꽉 찬 버건디 버튼이 없고 공지 보기 줄만 남긴다
  const finishedWithUrl = task(
    [step("신청", { ...DONE, url: "https://forms.gle/done" })],
    -1,
    {
      key: "notice:f1",
      kind: "notice",
      standing: "finished",
      title: "끝낸 대회",
      notice: notice({ id: "f1", title: "끝낸 대회" }),
      saved_ids: ["f1"],
      is_mine: true,
    },
  );
  const finishedDetail = detailOf({ id: "f1", apply_url: "https://forms.gle/done", is_closed: false });
  const finishedModel = buildTaskPageModel({ task: finishedWithUrl, detail: finishedDetail, now: NOW });
  assert.equal(finishedModel.door, null);
  assert.equal(finishedModel.showNoticeRow, true);

  // 10-a. 법정 공휴일도 대체공휴일과 같이 목록에서 뺀다
  assert.equal(isListExcludedAcademicEvent("삼일절"), true);
  assert.equal(isListExcludedAcademicEvent("현충일"), true);
  assert.equal(isListExcludedAcademicEvent("대체공휴일(설날)"), true);

  // 10-b. 마감 이름에 콜론(:)이 들어 있어도 지워지지 않게 timeText/labelText를 나눈다
  const colonBookmark: BookmarkRecord = {
    student_id: "s1",
    notice_id: "colon1",
    is_registered: true,
    selected_deadline_label: "트랙 A: 온라인 접수",
    selected_starts_at: "2027-01-05",
    selected_ends_at: "2027-01-09T18:00",
    deadlines: [{ label: "트랙 A: 온라인 접수", starts_at: "2027-01-05", ends_at: "2027-01-09T18:00", state: "open" }],
    memo: "",
    created_at: "2026-12-28T00:00:00Z",
    applied_at: "",
    state: "open",
    notice: notice({ id: "colon1", title: "콜론 마감 안내", bookmarked: true }),
  };
  const colonEntries = buildDayNoticeEntries([colonBookmark], "2027-01-06", "2026-12-28");
  assert.equal(colonEntries[0].labelText, "트랙 A: 온라인 접수");
});
