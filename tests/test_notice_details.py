from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from app.adapters.ai.condition_reader import ConditionReader, still_quoted
from app.domain.earlier_reading import EarlierReading
from app.domain.eligibility import Detail, Duty, EligibilityCriteria, Glance, GlanceValue, Slot
from app.domain.notice import Notice, NoticePurpose
from app.domain.notice_doubts import NoticeDoubts
from tests.support.notices import make_notice

BODY = """제출서류: 신청서, 성적증명서 각 1부
접수처: 복지관 202호 (방문 접수)
선발방법: 서류 70%, 면접 30%
활동시간: 매주 화요일 14시~16시, 새빛관 B102호
기숙사 지원자는 통장사본 제출"""


def _item(slot: str, text: str, quote: str, program: str = "", source: str = "body") -> dict:
    return {"slot": slot, "text": text, "quote": quote, "program": program, "source": source}


PAPERS = _item("paper", "신청서, 성적증명서 1부씩", "제출서류: 신청서, 성적증명서 각 1부")
PLACE = _item("where", "복지관 202호 방문", "접수처: 복지관 202호 (방문 접수)")
PICK = _item("select", "서류 70%, 면접 30%", "선발방법: 서류 70%, 면접 30%")
WORK = _item(
    "activity", "매주 화 14~16시 새빛관 B102호", "활동시간: 매주 화요일 14시~16시, 새빛관 B102호"
)


def _read(*details: dict, **more) -> EligibilityCriteria:
    return ConditionReader(BODY, saw_images=False).read({"details": list(details), **more})


def _notice(who: EligibilityCriteria) -> Notice:
    more = {"source_board": "main", "department": "교육지원팀", "body_text": BODY}
    return make_notice("n", "모집", purpose=NoticePurpose.EXPERIENCE, eligibility=who, **more)


def test_each_fact_goes_to_its_own_slot_in_a_fixed_order() -> None:
    who = _read(WORK, PICK, PLACE, PAPERS)
    assert who.dropped == ()
    assert [row["slot"] for row in who.details_by_slot()] == [
        "paper",
        "where",
        "select",
        "activity",
    ]
    assert who.details_by_slot()[1]["items"] == [{"text": "복지관 202호 방문", "program": ""}]


def test_a_fact_that_does_not_match_the_page_is_dropped_and_told() -> None:
    wrong_room = {**PLACE, "text": "복지관 303호 방문"}
    made_up = _item("paper", "추천서", "추천서 1부")
    no_slot = _item("other", "새빛관 B102호", "새빛관 B102호")
    who = _read(PAPERS, wrong_room, made_up, no_slot)
    assert [d.text for d in who.details] == [PAPERS["text"]]
    assert set(who.dropped) == {"복지관 303호 방문", "추천서", "새빛관 B102호"}


def test_a_fact_belongs_to_the_branch_it_names() -> None:
    programs = [{"name": n, "benefit_text": "", "open_to": ""} for n in ("기숙사", "생활비")]
    quote = "기숙사 지원자는 통장사본 제출"
    who = _read(
        _item("paper", "통장사본", quote, "기숙사"),
        _item("paper", "통장사본 제출", quote, "해외연수"),
        programs=programs,
    )
    assert [(d.text, d.program) for d in who.details] == [("통장사본", "기숙사")]
    assert who.dropped == ("통장사본 제출",)
    # 갈래가 없는 공지에서는 이름을 붙이지 않는다
    assert [d.program for d in _read(_item("paper", "통장사본", quote, "기숙사")).details] == [""]


def test_facts_are_saved_and_older_notices_keep_their_shape() -> None:
    who = _read(PAPERS, PLACE)
    assert EligibilityCriteria.from_dict(who.to_dict()) == who
    assert "details" not in EligibilityCriteria(duties=(Duty("방문만"),)).to_dict()
    shown = _notice(who).to_detail_dict(datetime(2026, 12, 21))["eligibility"]
    assert [row["slot"] for row in shown["details"]] == ["paper", "where"]
    before = _notice(EligibilityCriteria()).to_detail_dict(datetime(2026, 12, 21))
    assert before["eligibility"]["details"] == []


def test_masking_reaches_the_facts() -> None:
    who = _read(PLACE).map_text(lambda text: text.replace("202호", "[호실]"))
    assert (who.details[0].text, "202" in who.details[0].quote) == ("복지관 [호실] 방문", False)


def test_what_moved_out_of_the_warnings_is_not_shown_twice() -> None:
    older = EligibilityCriteria(
        duties=(Duty("성적증명서 1부 제출", "성적증명서 각 1부"),), quoted=True
    )
    assert _read(PAPERS).filled_from(older).duties == ()
    empty = EligibilityCriteria(quoted=True)
    assert empty.filled_from(replace(older, details=_read(PICK).details)).details


def test_a_fact_missed_by_the_next_reading_is_brought_back() -> None:
    earlier = EarlierReading.of(_notice(_read(PLACE, PICK)))
    assert "접수처 복지관 202호 방문" in earlier.numbered()
    again = earlier.kept_in(_read(PICK), {}, lambda quote: quote in BODY)
    assert {d.slot for d in again.details} == {Slot.WHERE, Slot.SELECT}


def test_a_fact_the_school_removed_goes_away() -> None:
    who = _read(PLACE, PICK)
    left = still_quoted(who, BODY.replace("접수처: 복지관 202호 (방문 접수)", ""))
    assert [d.slot for d in left.details] == [Slot.SELECT]
    assert isinstance(left.details[0], Detail)


def test_lines_left_without_an_answer_reach_the_admin() -> None:
    who = EligibilityCriteria(quoted=True, unanswered=("접수처: 복지관 202호",))
    assert EligibilityCriteria.from_dict(who.to_dict()) == who
    found = NoticeDoubts(_notice(who), datetime(2026, 12, 21)).found()
    assert found == ["답하지 못한 줄: 접수처: 복지관 202호"]


def test_a_long_list_of_papers_is_kept_whole() -> None:
    names = [f"{n}번째 서류 확인서" for n in range(1, 9)]
    quote = f"제출서류: {', '.join(names)}"
    who = ConditionReader(quote, saw_images=False).read(
        {"details": [_item("paper", ", ".join(names), quote)]}
    )
    assert (len(who.details), who.dropped) == (1, ())


def test_a_period_ending_with_a_dotted_day_is_a_date() -> None:
    page = "입주 2027. 2. 27(토) 부터 퇴관 2027. 12. 25(토) 까지"
    read = ConditionReader(page, saw_images=False).read
    right = _item("activity", "2027.2.27~12.25 거주", page)
    wrong = _item("activity", "2027.2.27~12.24 거주", page)
    who = read({"details": [right, wrong]})
    assert [d.text for d in who.details] == [right["text"]]
    assert who.dropped == (wrong["text"],)


def test_the_entry_year_may_come_from_the_head_of_the_table() -> None:
    page = "2017학번 입학자부터\n이공계열은 6학기말까지 114학점 이상 취득"
    quote = "이공계열은 6학기말까지 114학점 이상 취득"

    def rule(text: str) -> dict:
        more = {"role": "must", "about": "other", "values": [], "when": "unsure"}
        return {"text": text, "quote": quote, "source": "body", "program": "", **more}

    right, wrong = "2017학번부터 이공계열 114학점", "2019학번부터 이공계열 114학점"
    who = ConditionReader(page, saw_images=False).read({"conditions": [rule(right), rule(wrong)]})
    assert [c.text for c in who.conditions] == [right]
    assert not who.conditions[0].is_sure


def _value(kind: str, text: str, quote: str) -> dict:
    return {"kind": kind, "text": text, "quote": quote, "source": "body"}


def test_glance_keeps_one_proved_short_value_of_each_kind() -> None:
    who = _read(
        glance=[
            _value("apply", "202호 방문", "접수처: 복지관 202호 (방문 접수)"),
            _value("place", "새빛관 B102호", "활동시간: 매주 화요일 14시~16시, 새빛관 B102호"),
            _value("place", "복지관", "접수처: 복지관 202호 (방문 접수)"),  # 같은 갈래는 하나만
            _value("people", "30명", "선발방법: 서류 70%, 면접 30%"),  # 원문에 없는 수
            _value(
                "period", "매주 화요일 오후 14시부터 16시까지", "활동시간: 매주 화요일 14시~16시"
            ),
        ]
    )
    assert who.glance_rows() == [
        {"label": "장소", "value": "새빛관 B102호"},
        {"label": "신청", "value": "202호 방문"},
    ]
    assert EligibilityCriteria.from_dict(who.to_dict()).glance == who.glance
    assert who.map_text(str.upper).glance[0].kind is Glance.APPLY


def test_glance_days_look_the_same_and_one_value_alone_is_not_shown() -> None:
    body = "교육기간: 2027.01.04~01.08, 접수: 이메일"
    read = ConditionReader(body, saw_images=False).read
    period = _value("period", "2027.01.04~01.08", "교육기간: 2027.01.04~01.08")
    assert read({"glance": [period]}).glance_rows() == []
    assert read({"glance": [period, _value("apply", "이메일", "접수: 이메일")]}).glance_rows() == [
        {"label": "교육 기간", "value": "27.1.4~1.8"},
        {"label": "신청", "value": "이메일"},
    ]


@pytest.mark.parametrize(
    ("quote", "label"),
    [
        ("교육기간: 2027.01.04~01.08", "교육 기간"),
        ("입사기간: 2027. 2. 20. ~ 12. 31.", "거주 기간"),
        ("활동기간 2027년 2월~11월", "활동 기간"),
        ("인턴 근무기간 : 2027.1.4 ~ 2.26", "근무 기간"),
        ("인턴십 기간 : 2027년 2월 초 입사 예정, 6개월", "근무 기간"),
    ],
)
def test_the_period_is_named_after_what_it_is(quote: str, label: str) -> None:
    assert GlanceValue(Glance.PERIOD, "27.1.4~1.8", quote).label == label
    assert GlanceValue(Glance.PEOPLE, "30명", quote).label == "인원"
