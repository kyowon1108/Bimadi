from __future__ import annotations

from app.adapters.ai.grounding import GroundingValidator
from app.adapters.ai.llm_analyzers import _to_analysis_result
from app.adapters.ai.second_look import SecondLook
from app.ports.gateways import AnalysisResult

PAGE = """청년가게 모집
2호점 운영시간 평일 9시~18시
제출서류: 신청서 1부, 추천서 1부
신청기간: 2027. 1. 4. ~ 1. 15.
접수처: 복지관 202호"""


def _settle(payload: dict) -> AnalysisResult:
    return _to_analysis_result(payload, GroundingValidator(), PAGE)


def _fact(text: str, quote: str, number: int = 0, replaces: str = "", **more) -> dict:
    return {
        "text": text,
        "quote": quote,
        "source": "body",
        "program": "",
        "number": number,
        "replaces": replaces,
        **more,
    }


def _day(label: str, ends_at: str, quote: str, replaces: str = "") -> dict:
    return {
        "label": label,
        "kind": "apply",
        "starts_at": "2027-01-04",
        "ends_at": ends_at,
        "source": "body",
        "evidence_quote": quote,
        "number": 1,
        "replaces": replaces,
    }


HOURS = "2호점 운영시간 평일 9시~18시"
PERIOD = "신청기간: 2027. 1. 4. ~ 1. 15."
FIRST = {
    "summary": "가게를 운영할 청년을 뽑습니다",
    "conditions": [],
    "details": [],
    "duties": [_fact("평일 9~18시 운영", HOURS), _fact("보증금 없음", "보증금 없음")],
    "deadlines": [_day("신청", "2027-01-15", PERIOD)],
}


def _look(first: dict = FIRST) -> SecondLook:
    return SecondLook(first, _settle(first), PAGE)


def _after(second: dict) -> AnalysisResult:
    return _settle(_look().merged(second, _settle))


def _duties(result: AnalysisResult) -> list[str]:
    return [d.text for d in result.eligibility.duties]


def test_new_facts_join_the_first_answer() -> None:
    papers = _fact("신청서, 추천서", "제출서류: 신청서 1부, 추천서 1부", 1, slot="paper")
    result = _after({"details": [papers]})
    assert [d.text for d in result.eligibility.details] == ["신청서, 추천서"]
    assert _duties(result) == ["평일 9~18시 운영"]
    assert [d.label for d in result.deadlines] == ["신청"]


def test_a_fuller_wording_takes_the_place_of_the_old_one() -> None:
    fuller = _fact("2호점 평일 9~18시", HOURS, 1, replaces="평일 9~18시 운영")
    assert _duties(_after({"duties": [fuller]})) == ["2호점 평일 9~18시"]


def test_the_old_wording_stays_when_the_new_one_fails() -> None:
    wrong = _fact("2호점 평일 9~21시", HOURS, 1, replaces="평일 9~18시 운영")
    assert _duties(_after({"duties": [wrong]})) == ["평일 9~18시 운영"]


def test_a_deadline_is_never_lost_to_a_failed_correction() -> None:
    made_up = _day("서류 제출", "2027-01-15", "서류 제출은 1월 15일까지", replaces="신청")
    assert [(d.label, d.ends_at) for d in _after({"deadlines": [made_up]}).deadlines] == [
        ("신청", "2027-01-15")
    ]
    named = _day("서류 접수", "2027-01-15", PERIOD, replaces="신청")
    assert [d.label for d in _after({"deadlines": [named]}).deadlines] == ["서류 접수"]


def test_a_fact_can_move_to_another_slot() -> None:
    moved = _fact("2호점 평일 9~18시", HOURS, 1, replaces="평일 9~18시 운영", slot="activity")
    result = _after({"details": [moved]})
    assert _duties(result) == []
    assert [d.slot.value for d in result.eligibility.details] == ["activity"]


def test_a_corrected_value_is_no_longer_reported_as_dropped() -> None:
    assert "보증금 없음" in _after({}).eligibility.dropped
    place = _fact("복지관 202호", "접수처: 복지관 202호", replaces="보증금 없음", slot="where")
    assert _after({"details": [place]}).eligibility.dropped == ()


def test_the_same_words_are_not_added_twice() -> None:
    again = _fact("평일 9~18시 운영", HOURS, 1)
    assert _duties(_after({"duties": [again]})) == ["평일 9~18시 운영"]
    period = _day("신청", "2027-01-15", PERIOD)
    assert len(_after({"deadlines": [period]}).deadlines) == 1


def test_only_what_is_missing_is_asked_again() -> None:
    look = _look()
    asked = [line.text for line in look.lines]
    assert "제출서류: 신청서 1부, 추천서 1부" in asked and "접수처: 복지관 202호" in asked
    assert HOURS not in asked and PERIOD not in asked
    question = look.question()
    assert "답에 없는 말: 신청서, 추천서" in question
    assert "보증금 없음" in question.split("<rejected>")[1]
    assert HOURS not in question.split("<answer>")[1].split("</answer>")[0]  # 근거는 보내지 않는다


def test_a_full_answer_is_not_asked_again() -> None:
    full = {
        **FIRST,
        "details": [
            _fact("신청서 1부, 추천서 1부", "제출서류: 신청서 1부, 추천서 1부", slot="paper"),
            _fact("복지관 202호", "접수처: 복지관 202호", slot="where"),
        ],
    }
    assert _look(full).is_needed  # 버린 `보증금 없음`이 남아 있다
    kept = {**full, "duties": [full["duties"][0]]}
    assert not _look(kept).is_needed


def test_a_notice_to_just_know_is_not_asked_again_unless_there_is_a_deadline() -> None:
    assert _look({**FIRST, "intent": "know"}).is_needed  # 신청 기한이 있으면 알림이 아니다
    only_hours = {**FIRST, "intent": "know", "deadlines": []}
    assert not _look(only_hours).is_needed
    assert _look({**only_hours, "intent": "choose"}).is_needed


def test_lines_without_an_answer_are_told() -> None:
    look = _look()
    place = next(n for n, line in enumerate(look.lines, start=1) if "202호" in line.text)
    papers = next(n for n, line in enumerate(look.lines, start=1) if "추천서" in line.text)
    fact = _fact("복지관 202호", "접수처: 복지관 202호", place, slot="where")
    assert look.unanswered({"details": [fact]}) == ("제출서류: 신청서 1부, 추천서 1부",)
    said = {"details": [fact], "nothing": [{"number": papers, "why": "said"}]}
    assert look.unanswered(said) == ()


def test_the_first_answer_is_left_as_it_was() -> None:
    before = repr(FIRST)
    _after({"duties": [_fact("2호점 평일 9~18시", HOURS, 1, replaces="평일 9~18시 운영")]})
    assert repr(FIRST) == before
