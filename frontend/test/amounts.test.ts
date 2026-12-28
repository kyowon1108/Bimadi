// 금액과 짧은 글(규격 R7), 예정 공지의 근거(R8).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { cardTitle, compactWon, noticeFacts, splitAmountPrefix, splitAmountUnit } from "@/features/notices/noticeFacts";
import { upcomingBenefitLabel, upcomingRowEvidenceLabel } from "@/features/notices/upcoming";
import { fitCandidates } from "@/shared/lib/fitLine";
import { deadline, notice, upcoming } from "./helpers";

const PAIRS: Record<string, string> = { "(": ")", "[": "]", "「": "」", "『": "』" };

function bracketsMatch(text: string): boolean {
  const open: string[] = [];
  for (const ch of text) {
    if (ch in PAIRS) open.push(PAIRS[ch]);
    else if (Object.values(PAIRS).includes(ch) && open.pop() !== ch) return false;
  }
  return open.length === 0;
}

const digits = (text: string) => text.replace(/\D/g, "");
const card = (benefit: string) => noticeFacts(notice({ benefit_text: benefit })).amountText;

test("an amount is never rewritten", () => {
  const last = "발생이자 전액(1~7분위·다자녀)";
  assert.equal(upcomingRowEvidenceLabel(upcoming({ last_benefit_text: last })), `작년 ${last}`);
  assert.equal(upcomingBenefitLabel(last), last);
  assert.equal(card("유니폼(30만원 상당)"), "유니폼(30만원 상당)");
  assert.equal(card("수료 장학금 200만원"), "수료 장학금 200만원");
  assert.equal(card("총상금 1,080만원(대상 300만원)"), "총상금 1,080만원(대상 300만원)");
  assert.equal(card("시급 10,320원~12,790원"), "시급 10,320원~12,790원");
  const course = "최대 수강료 100% 환급 + 정기토익 응시료 52,500원";
  assert.equal(upcomingRowEvidenceLabel(upcoming({ last_benefit_text: course })), `작년 ${course}`);
});

test("only round amounts from a million won are shortened", () => {
  assert.equal(card("월 2,800,000원"), "월 280만원");
  assert.equal(compactWon("학기별 12,420,000원"), "학기별 1,242만원");
  assert.equal(compactWon("52,500원"), "52,500원");
  assert.equal(compactWon("990,000원"), "990,000원");
  assert.equal(compactWon("3,083,340원"), "3,083,340원");
  assert.equal(compactWon("10,320원~12,790원"), "10,320원~12,790원");
  assert.equal(compactWon("1,000,000원 ~ 3,000,000원"), "100만원 ~ 300만원");
});

test("what is not money is not put in the amount place", () => {
  assert.equal(card(""), "");
  assert.equal(card("기념품 제공"), "");
  assert.equal(card("수업료 면제"), "수업료 면제");
  assert.equal(noticeFacts(notice({ benefit_text: "연구조교장학금 50%~100%", purpose: "academic" })).amountText, "");
});

test("the detail splits the weight of an amount without touching its letters", () => {
  assert.deepEqual(splitAmountPrefix("학기별 150만원(최대 4학기)"), { prefix: "학기별", amount: "150만원(최대 4학기)" });
  assert.deepEqual(splitAmountPrefix("유니폼(30만원 상당)"), { prefix: "", amount: "유니폼(30만원 상당)" });
  assert.deepEqual(splitAmountPrefix("30만원"), { prefix: "", amount: "30만원" });
  assert.deepEqual(splitAmountUnit("1,080만원(대상 300만원)", true), { num: "1,080", unit: "만원(대상 300만원)" });
  assert.deepEqual(splitAmountUnit("2,800,000원", true), { num: "2,800,000", unit: "원" });
  const whole = noticeFacts(notice({ benefit_text: "등록금 전액 + 학기별 250만원" }));
  assert.deepEqual([whole.amountPrefix, whole.amount], ["", "등록금 전액 + 학기별 250만원"]);
});

test("every shown amount keeps its brackets", () => {
  const texts: string[] = JSON.parse(readFileSync(new URL("./amounts.json", import.meta.url), "utf8"));
  assert.ok(texts.length >= 30, "금액 묶음이 비었다");
  for (const text of texts) {
    assert.ok(bracketsMatch(text), `묶음의 글부터 괄호가 안 맞는다: ${text}`);
    const facts = noticeFacts(notice({ benefit_text: text }));
    const shown = [facts.amountText, upcomingBenefitLabel(text, true), upcomingBenefitLabel(text)];
    for (const one of shown) {
      if (!one) continue;
      assert.ok(bracketsMatch(one), `${text} → ${one}`);
      // 줄인 것은 만원으로 떨어지는 100만원 이상뿐이다. 나머지는 숫자가 그대로다
      assert.ok(one === text || one === compactWon(text), `${text} → ${one}`);
      if (one !== text) assert.ok(/\d{3},\d{3}\s*원/.test(text) && digits(one) !== digits(text), `${text} → ${one}`);
    }
    // 상세에서 나눈 앞말과 금액을 이으면 받은 글자다
    const joined = [facts.amountPrefix, facts.amount].filter(Boolean).join(" ");
    if (joined) assert.equal(joined.replace(/\s/g, ""), text.replace(/\s/g, ""), text);
    if (joined) assert.ok(bracketsMatch(facts.amountPrefix) && bracketsMatch(facts.amount), text);
  }
});

test("a date at the end of the title is dropped when the deadline is shown", () => {
  const dated = notice({
    title: "[입학] 2027학년도 전기 대학원 학석사연계과정 지원 학생 모집(12.14~12.28)",
    department: "일반대학원",
    primary_deadline: deadline("2026-12-28T16:00", "2026-12-14"),
  });
  assert.equal(cardTitle(dated), "2027학년도 전기 대학원 학석사연계과정 지원 학생 모집");
  // 마감을 따로 보이지 않으면 제목의 날짜가 유일한 날짜다
  assert.equal(cardTitle({ ...dated, primary_deadline: null }), "2027학년도 전기 대학원 학석사연계과정 지원 학생 모집(12.14~12.28)");
  const until = notice({
    title: "[공학교육혁신센터]AI 실무 트렌드 마스터: Web app 빌드업 챌린지(~12/29)",
    department: "공학교육혁신센터",
    primary_deadline: deadline("2026-12-29"),
  });
  assert.equal(cardTitle(until), "AI 실무 트렌드 마스터: Web app 빌드업 챌린지");
});

test("a bracket that is part of the name stays", () => {
  const open = { primary_deadline: deadline("2026-12-31T17:30") };
  assert.equal(cardTitle(notice({ ...open, title: "장소사용 신청 안내(2027년 1월)" })), "장소사용 신청 안내(2027년 1월)");
  assert.equal(
    cardTitle(notice({ ...open, title: "[공학교육혁신센터] 한양대 ERICA 주관 비교과 프로그램(1월) 참가자 모집", department: "전기공학과" })),
    "[공학교육혁신센터] 한양대 ERICA 주관 비교과 프로그램(1월) 참가자 모집",
  );
  assert.equal(
    cardTitle(notice({ ...open, title: "참빛핵심역량 진단 참여 안내(2학년/3학년/4학년 대상)" })),
    "참빛핵심역량 진단 참여 안내(2학년/3학년/4학년 대상)",
  );
  assert.equal(
    cardTitle(notice({ ...open, title: "[졸업] 2026학년도 전기(2027년 2월) 2차 졸업사정 안내", department: "법학부" })),
    "2026학년도 전기(2027년 2월) 2차 졸업사정 안내",
  );
  assert.equal(
    cardTitle(notice({ ...open, title: "[취업] [PTKOREA/인턴] 콘텐츠 기획 업무 보조 채용공고", department: "경영대학" })),
    "[PTKOREA/인턴] 콘텐츠 기획 업무 보조 채용공고",
  );
});

test("a line that does not fit loses whole fields", () => {
  assert.deepEqual(fitCandidates(["월 50만원", "학생복지팀"]), [["월 50만원", "학생복지팀"], ["월 50만원"], ["학생복지팀"], []]);
  assert.deepEqual(fitCandidates(["", "학생복지팀"]), [["학생복지팀"], []]);
  assert.deepEqual(fitCandidates([]), [[]]);
  for (const line of fitCandidates(["시설 사용료 50% 감면 + 기본형 간판 설치 50% 지원", "창업지원단"])) {
    assert.ok(line.every((part) => !part.includes("…")));
  }
});

test("an expected row always says why", () => {
  assert.equal(upcomingRowEvidenceLabel(upcoming({ years: [2026, 2025, 2024, 2023] })), "4년째");
  assert.equal(upcomingRowEvidenceLabel(upcoming({ last_benefit_text: "등록금 전액", years: [2026, 2025] })), "작년 등록금 전액");
  assert.equal(upcomingRowEvidenceLabel(upcoming({ years: [2026] })), "작년에 올라옴");
});

test("a day fixed in the calendar is not called last years", () => {
  const fixed = upcoming({ kind: "fixed", when: "2.1 ~ 2.26", starts_on: "2027-02-01", ends_on: "2027-02-26", years: [] });
  assert.equal(upcomingRowEvidenceLabel(fixed), "");
});
