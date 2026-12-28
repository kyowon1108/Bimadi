"""같은 공지를 다시 읽을 때 전에 읽은 사실을 잃지 않는다."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

from app.adapters.ai.grounding import GroundingValidator
from app.adapters.ai.llm_analyzers import AnthropicNoticeAnalyzer
from app.adapters.ai.redactor import PiiRedactor
from app.domain.earlier_reading import EarlierReading, LeftOut
from app.domain.eligibility import Condition, Duty, EligibilityCriteria, Role
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from app.domain.notice_doubts import NoticeDoubts
from tests.support.notices import due, make_notice

NOW = datetime(2027, 1, 5, 9, 0)

OLD = EligibilityCriteria(
    conditions=(
        Condition("평점 3.0 이상", quote="평점 3.0 이상인 자"),
        Condition("복학예정자도 가능", Role.EXCEPTION, program="생활비"),
    ),
    duties=(Duty("국가장학금 1차 신청 필수", "010-1234-5678 문의"),),
    quoted=True,
)


def _notice(*days: DeadlineSpec, title: str = "모집 안내", **more) -> Notice:
    usual = {"source_board": "main", "department": "교육지원팀", "purpose": NoticePurpose.MONEY}
    return make_notice("n", title, *days, **(usual | more))


def _who(*texts: str) -> EligibilityCriteria:
    return EligibilityCriteria(conditions=tuple(Condition(t) for t in texts), quoted=True)


def test_every_earlier_fact_gets_a_number() -> None:
    earlier = EarlierReading.of(_notice(eligibility=OLD))
    assert earlier.numbered().splitlines() == [
        "1. 조건 평점 3.0 이상 (원문: 평점 3.0 이상인 자)",
        "2. 예외 [생활비] 복학예정자도 가능",
        "3. 주의 국가장학금 1차 신청 필수 (원문: 010-1234-5678 문의)",
    ]


def _again(who: EligibilityCriteria, left_out: dict[int, str], source: str = ""):
    earlier = EarlierReading.of(_notice(eligibility=OLD))
    return earlier.kept_in(who, left_out, lambda quote: quote in source)


def test_a_fact_that_is_still_written_comes_back() -> None:
    fewer = _who("재학생만")
    source = "평점 3.0 이상인 자"
    # 말없이 빠뜨려도, 원문에 없다고 잘못 말해도 되살린다
    for why in ({}, {1: LeftOut.ABSENT}):
        found = _again(fewer, why, source)
        assert [c.text for c in found.conditions] == ["재학생만", "평점 3.0 이상"]
    # 틀렸다거나 대상이 아니라고 하면 원문에 있더라도 사람이 본다
    found = _again(fewer, {1: LeftOut.WRONG}, source)
    assert len(found.conditions) == 1 and "평점 3.0 이상" in found.forgotten


def test_a_fact_is_let_go_only_for_a_reason_that_holds() -> None:
    same = _who("직전학기 평점 3.0 이상", "복학 예정자도 가능", "국가장학금 1차 미신청 시 탈락")
    assert _again(same, {}).forgotten == ()
    fewer = _who("직전학기 평점 3.0 이상", "국가장학금 신청 필수")
    lost = ("복학예정자도 가능", "국가장학금 1차 신청 필수")
    assert _again(fewer, {}).forgotten == lost
    assert _again(fewer, {2: LeftOut.MERGED, 3: LeftOut.ELSEWHERE}).forgotten == ()
    # 인용이 원문에서 사라졌으면 정말 없는 것이다. 인용이 없는 옛말은 알 수 없어 사람이 본다
    assert _again(fewer, {2: LeftOut.ABSENT, 3: LeftOut.ABSENT}).forgotten == lost[:1]
    assert EarlierReading().kept_in(fewer, {}, lambda _: True) == fewer


def test_words_read_from_a_picture_are_not_let_go() -> None:
    drawn = EligibilityCriteria(conditions=(Condition("서명 필수", quote="서명", from_image=True),))
    earlier = EarlierReading.of(_notice(eligibility=drawn))
    found = earlier.kept_in(_who(), {1: LeftOut.ABSENT}, lambda _: False)
    assert found.forgotten == ("서명 필수",)


def test_the_checklist_is_masked_and_what_disappears_reaches_the_owner() -> None:
    asked = []
    answer = {
        "is_spam": False,
        "poster_number": 0,
        "topics": [],
        "purpose": "money",
        "summary": "장학생을 뽑습니다",
        "benefit_text": "",
        "apply_method": "",
        "eligibility_summary": "",
        "programs": [],
        "conditions": [],
        "duties": [],
        "ended_quote": "",
        "deadlines": [],
        "left_out": [{"number": 1, "why": "다른 칸에 담음"}],
    }

    def create(**kw: object) -> SimpleNamespace:
        asked.append(kw["messages"][0]["content"])
        block = SimpleNamespace(type="text", text=json.dumps(answer))
        return SimpleNamespace(stop_reason="end_turn", content=[block])

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    reader = AnthropicNoticeAnalyzer("x", PiiRedactor(), GroundingValidator(), client=client)
    base = {"title": "장학생", "body_text": "모집", "board_label": "", "department": ""}
    old = _notice(due("신청", "2099-01-01"), eligibility=OLD)

    found = reader.analyze(**base, posted_at="2026-12-01", earlier=EarlierReading.of(old))
    assert "확인 목록" in asked[0][-1]["text"] and "010-1234-5678" not in asked[0][-1]["text"]
    lost = ("복학예정자도 가능", "국가장학금 1차 신청 필수")
    assert found.eligibility.forgotten == lost
    assert EligibilityCriteria.from_dict(found.eligibility.to_dict()).forgotten == lost
    again = replace(old, eligibility=found.eligibility)
    assert NoticeDoubts(again, NOW).found() == [f"다시 읽으며 사라진 말: {' / '.join(lost)}"]
    assert "forgotten" not in json.dumps(again.to_detail_dict(NOW), ensure_ascii=False)

    assert reader.analyze(**base, posted_at="2026-12-01").eligibility.forgotten == ()
    assert len(asked[1]) == 1  # 처음 읽는 공지에는 목록이 없다


def test_a_cited_scholarship_says_that_its_day_is_a_deadline() -> None:
    quote = "국가장학금 1차 신청기간: 2027. 1. 7.까지"
    own = DeadlineSpec("신청", DeadlineKind.APPLY, "2026-12-01")
    cited = DeadlineSpec(
        "국가장학금 1차 신청", DeadlineKind.APPLY, "2027-01-07", None, False, quote
    )
    shown = _notice(own, cited, title="교내장학금 지급 안내").settled_deadlines()
    assert (shown[1].label, shown[1].kind) == ("국가장학금 1차 신청 마감", DeadlineKind.EVENT)


def test_the_same_line_told_in_other_words_does_not_come_twice() -> None:
    old = EligibilityCriteria(conditions=(Condition("직전학기 12학점", quote="12학점 이상 이수"),))
    new = EligibilityCriteria(
        conditions=(Condition("지난 학기에 열두 학점 넘게", quote="직전학기 12학점 이상 이수"),)
    )
    earlier = EarlierReading.of(_notice(eligibility=old))
    found = earlier.kept_in(new, {}, lambda _: True)
    assert len(found.conditions) == 1 and found.forgotten == ("직전학기 12학점",)
