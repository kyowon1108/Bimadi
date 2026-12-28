import assert from "node:assert/strict";
import { test } from "node:test";
import type { Inbox, NoticeValues, Upkeep, UpkeepItem } from "@/features/admin/adminApi";
import { tabOfSignal } from "@/features/admin/alertText";
import { adminHref, countOf, decisionsOf } from "@/features/admin/decisions";
import { fieldsOf } from "@/features/admin/noticeValues";
import { groupUpkeep, isOpen, upkeepDate } from "@/features/admin/upkeepText";
import { offParts, pausedOf } from "@/features/admin/pauseText";
import { noticeHash, placeOf } from "@/features/admin/places";

const item = (kind: UpkeepItem["kind"], day: string, over: Partial<UpkeepItem> = {}): UpkeepItem => ({
  id: `${kind}-${day}`,
  kind,
  title: `${kind} ${day}`,
  day,
  until: "",
  url: "",
  done_at: "",
  ...over,
});
const upkeep = (today: string, items: UpkeepItem[], deploy_blocked = ""): Upkeep => ({ today, items, to_decide: [], deploy_blocked });
const days = (items: UpkeepItem[]) => items.map((i) => i.day);

test("운영 달력은 지금, 이번 주 일요일까지, 그 뒤로 묶는다", () => {
  const all = [item("newer", ""), item("answer", "2026-12-18"), item("task", "2026-12-28"), item("answer", "2027-01-03"), item("task", "2027-01-04")];
  const { now, week, later } = groupUpkeep(upkeep("2026-12-28", all));
  assert.deepEqual([days(now), days(week), days(later)], [["", "2026-12-18", "2026-12-28"], ["2027-01-03"], ["2027-01-04"]]);
  assert.deepEqual(days(groupUpkeep(upkeep("2027-01-03", all)).later), ["2027-01-04"]); // 일요일
});

test("오늘 배포를 막는 날은 맨 위에 따로 있어 목록에서 뺀다", () => {
  const busy = item("busy", "2027-02-18");
  assert.equal(groupUpkeep(upkeep("2027-02-18", [busy], "수강신청")).now.length, 0);
  assert.equal(groupUpkeep(upkeep("2027-02-18", [busy])).now.length, 1); // 배포하기로 풀었다
});

test("몰리는 날과 끝낸 일은 세지 않는다", () => {
  assert.equal(isOpen(item("busy", "2027-02-18")), false);
  assert.equal(isOpen(item("task", "2026-12-28", { done_at: "2026-12-28T10:00:00+09:00" })), false);
  assert.equal(isOpen(item("task", "2026-12-28")), true);
});

test("여러 날 걸리는 일은 시작하면 끝나는 날만 적는다", () => {
  const task = item("task", "2026-12-31", { until: "2027-01-08" });
  assert.equal(upkeepDate(task, "2026-12-28"), "12.31 ~ 1.8 (금)");
  assert.equal(upkeepDate(task, "2027-01-02"), "~1.8 (금)");
  assert.equal(upkeepDate(item("answer", "2026-12-30"), "2026-12-28"), "12.30 (수)");
  assert.equal(upkeepDate(item("rule", ""), "2026-12-28"), "");
});

const decision = (kind: string, over: Partial<Upkeep["to_decide"][number]> = {}) => ({ id: `${kind}/x`, kind, title: kind, why: "", day: "", url: "", ...over });
const inbox = (count: number) => ({ counts: { new: count, checked: 0 }, items: count ? [{ detail: "마감이 달라요", title: "장학생 모집" }] : [] }) as unknown as Inbox;
const calm = { board_troubles: [] };

test("정할 것이 없으면 비어 있다", () => {
  assert.deepEqual(decisionsOf([], inbox(0), calm), []);
  assert.deepEqual(decisionsOf([], undefined, calm), []);
});

test("서버가 정한 차례를 따르고 수집 중단 게시판과 새 의견이 이어지고 할 일이 맨 뒤다", () => {
  const to_decide = [decision("ended"), decision("stale"), decision("task", { id: "task/ship" })];
  const board_troubles = [{ board: "b", name: "경영학부", reason: "404", since: 1_798_000_000 }];
  const rows = decisionsOf(to_decide, inbox(4), { board_troubles });
  assert.deepEqual(rows.map((r) => r.kind), ["마감 후 신청 표시", "기한 지난 답변", "수집 중단 게시판", "새 의견 4", "할 일"]);
  assert.deepEqual(rows.map((r) => r.taskId), [undefined, undefined, undefined, undefined, "ship"]);
  assert.equal(rows[3].title, "마감이 달라요");
});

test("모르는 갈래도 줄은 보인다", () => {
  const [row] = decisionsOf([decision("later", { title: "`복학`에 날짜가 없다", day: "2026-12-14" })], undefined, calm);
  assert.deepEqual([row.kind, row.title, row.day], ["", "‘복학’에 날짜가 없다", "12.14 (월)"]);
});

test("공지는 관리자의 공지 화면으로, 관리자 주소는 그 탭으로 연다", () => {
  assert.equal(adminHref("/notice/?id=dept-grad-71042"), "#notice/dept-grad-71042@today");
  assert.equal(adminHref("/admin/#notice/53740"), "#notice/53740@today"); // 고침의 줄은 서버가 관리자 주소를 준다
  assert.equal(adminHref("/admin/#ai"), "#ai");
  assert.equal(adminHref("/ask/view/?id=x"), "/ask/view/?id=x");
  assert.equal(adminHref(""), "");
});

test("합쳐진 탭의 옛 주소도 열린다", () => {
  const ids = ["", "#overview", "#ai", "#errors", "#requests", "#storage", "#alerts", "#server"].map((hash) => placeOf(hash).tab.id);
  assert.deepEqual(ids, ["today", "today", "collect", "server", "server", "server", "server", "server"]);
});

const deadline = (label: string, ends_at: string, over: Partial<NoticeValues["deadlines"][number]> = {}): NoticeValues["deadlines"][number] => ({
  label,
  kind: "apply",
  kind_label: "신청마감",
  is_actionable: true,
  is_dept_priority: false,
  starts_at: null,
  ends_at,
  evidence_quote: "",
  from_image: false,
  ...over,
});
const values = (over: Partial<NoticeValues> = {}): NoticeValues => ({ deadlines: [], benefit_text: "", apply_url: "", eligibility: [], ...over });
const changed = (now: NoticeValues, before?: NoticeValues | null) => fieldsOf(now, before).filter((f) => f.isChanged).map((f) => f.title);

test("주소의 공지 번호를 읽고, 주소로 바로 열면 메뉴는 의견함이다", () => {
  for (const id of ["53740", "dept-grad-71042", "a/b c%"]) {
    const place = placeOf(noticeHash(id));
    assert.deepEqual([place.tab.id, place.noticeId], ["inbox", id]);
  }
  assert.deepEqual([placeOf("#notice/").tab.id, placeOf("#notice/").noticeId], ["today", ""]);
  const opened = placeOf(noticeHash("a@b", "today")); // 오늘에서 열었으면 오늘로 돌아간다
  assert.deepEqual([opened.tab.id, opened.noticeId], ["today", "a@b"]);
  assert.equal(placeOf("#notice/%E0%A4").noticeId, "%E0%A4"); // 풀 수 없는 주소
});

test("다시 읽은 적이 없으면 달라진 칸이 없다", () => {
  const now = values({ deadlines: [deadline("신청", "2027-01-07")] });
  assert.deepEqual([changed(now), changed(now, null)], [[], []]);
});

test("마감의 해, 시각, 종류만 달라져도 달라진 것으로 보인다", () => {
  const before = values({ deadlines: [deadline("신청", "2027-01-07")] });
  for (const other of [
    deadline("신청", "2026-01-07"),
    deadline("신청", "2027-01-07T23:59"),
    deadline("신청", "2027-01-07", { starts_at: "2027-01-02" }),
    deadline("신청", "2027-01-07", { kind_label: "행사" }),
  ]) {
    const [field] = fieldsOf(values({ deadlines: [other] }), before);
    assert.equal(field.isChanged, true);
    assert.notDeepEqual([field.now[0].name, field.now[0].text], [field.before[0].name, field.before[0].text]); // 보이는 글자도 다르다
  }
});

test("차례와 근거의 말만 바뀐 것은 달라진 것이 아니다", () => {
  const [a, b] = [deadline("신청", "2027-01-07"), deadline("서류", "2027-01-09")];
  assert.deepEqual(changed(values({ deadlines: [{ ...b, evidence_quote: "1.9." }, a] }), values({ deadlines: [a, b] })), []);
  assert.deepEqual(changed(values({ eligibility: ["3학년"], benefit_text: "50만원" }), values({ eligibility: ["3학년", "4학년"] })), ["금액", "대상"]);
});

test("마감은 해와 시각까지 다 적고, 하루 안이면 날을 한 번만 적는다", () => {
  const text = (starts_at: string | null, ends_at: string) => fieldsOf(values({ deadlines: [deadline("신청", ends_at, { starts_at })] }))[0].now[0].text;
  assert.equal(text(null, "2027-01-07T23:59"), "2027.1.7 (목) 23:59");
  assert.equal(text("2027-02-18T10:00", "2027-02-18T15:00"), "2027.2.18 (목) 10:00 ~ 15:00");
  assert.equal(text("2026-11-24T09:00", "2027-01-07"), "2026.11.24 (화) 09:00 ~ 2027.1.7 (목)");
  assert.equal(text("2027-02-18", "2027-02-18T15:00"), "2027.2.18 (목) ~ 2027.2.18 (목) 15:00");
});

test("알림은 까닭을 볼 수 있는 탭으로 간다", () => {
  assert.deepEqual((["job_failures", "crawler_stale", "ai_failures", "shed", "p95_ms"] as const).map(tabOfSignal), ["collect", "collect", "collect", "server", "server"]);
});

test("스스로 채운 날짜는 맨 뒤에 알려만 두고 세지 않는다", () => {
  const rows = decisionsOf([decision("filled"), decision("unfilled"), decision("task", { id: "task/ship" })], inbox(0), calm);
  assert.deepEqual(rows.map((r) => r.kind), ["날짜 미반영", "할 일", "자동 반영 날짜"]);
  assert.equal(countOf(rows), 2);
});

test("중지한 것만 첫 화면에 서고, 설정으로 꺼진 것은 중지가 아니다", () => {
  const one = (id: "alerts" | "ai" | "crawl", over = {}) => ({ id, paused: false, at: "", by: "", off: false, off_parts: [], ...over });
  const switches = [one("alerts", { paused: true }), one("ai", { paused: true, off: true }), one("crawl")];
  assert.deepEqual(pausedOf(switches).map((s) => s.id), ["alerts"]);
  assert.equal(offParts(one("alerts", { off_parts: ["moved_deadlines"] })), "마감 변경 알림 설정 꺼짐");
  assert.equal(offParts(one("crawl")), "");
});
