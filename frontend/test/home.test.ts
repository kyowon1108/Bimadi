import assert from "node:assert/strict";
import { test } from "node:test";
import { isSameNotice } from "@/features/notices/groupNotices";
import { homeSections } from "@/features/notices/homeSections";
import { notice } from "./helpers";

const NOW = "2026-12-28T13:00";
const ids = (items: { id: string }[]) => items.map((n) => n.id);

test("home leaves out what the server marks as another department's or not for me", () => {
  const all = [
    notice({ id: "mine", title: "장학생 선발 안내 하나" }),
    notice({ id: "elsewhere", title: "다른 학과 프로그램 안내", is_elsewhere: true }),
    notice({ id: "cannot", title: "대학원생 서류 제출 안내", fit: "no" }),
    notice({ id: "life", title: "셔틀버스 운행일정 공지", purpose: "life" }),
    notice({ id: "closed", title: "이미 끝난 모집 공고", is_closed: true }),
  ];
  assert.deepEqual(ids(homeSections(all, NOW).latest), ["mine"]);
});

test("a department copy that stands for a school notice stays on home", () => {
  // 대표가 학과 글이어도 서버가 모두의 글이라고 했으면 보인다
  const copy = notice({ id: "copy", title: "[공학교육혁신센터] 비교과 프로그램 모집", department: "전기공학과", is_elsewhere: false });
  assert.deepEqual(ids(homeSections([copy], NOW).latest), ["copy"]);
});

test("the same post put up again is shown once, and two hosts are two posts", () => {
  const named = (title: string, department = "산학협력단") => ({ title, department });
  assert.ok(isSameNotice(named("2026학년도 2학기 수강신청 공고"), named("[공지] 2026학년도 2학기 수강신청 공고", "전자공학과")));
  assert.ok(
    isSameNotice(
      named("[공학교육혁신센터] Web app 빌드업 챌린지(~12/29)", "공학교육혁신센터"),
      named("[공학교육혁신센터] Web app 빌드업 챌린지", "전기공학과"),
    ),
  );
  assert.ok(isSameNotice(named("[로봇특성화대학사업단] 청년 뉴턴 2026 행사 안내"), named("[교육혁신원] 청년 뉴턴 2026 행사 안내")));
  assert.equal(
    isSameNotice(
      named("[도봉구청년창업센터] 모두의 창업 프로젝트 2기 설명회"),
      named("[구리시청년내일센터] 모두의 창업 프로젝트 2기 설명회"),
    ),
    false,
  );
  assert.ok(isSameNotice(named("벤처파크 강연 행사 안내 (11/26, 목)"), named("[행사] 벤처파크 강연 행사 안내 (11/26)")));
  assert.equal(isSameNotice(named("벤처파크 강연 행사 안내 (11/26)"), named("벤처파크 강연 행사 안내 (12/3)")), false);
});
