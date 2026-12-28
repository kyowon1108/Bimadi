"""첫 답에 중요한 것이 빠졌을 때 한 번 더 묻는 흐름."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.adapters.ai.grounding import GroundingValidator
from app.adapters.ai.llm_analyzers import AnthropicNoticeAnalyzer, BudgetedNoticeAnalyzer
from app.adapters.ai.reading_prompt import SCHEMA, SECOND_SCHEMA
from app.adapters.ai.redactor import PiiRedactor
from app.config import AppConfig
from app.domain.eligibility import EDITION_WITHOUT_DETAILS, READING_EDITION

BODY = """신청기간: 2027. 1. 15.까지
제출서류: 신청서 1부
접수처: 복지관 202호
담당 010-1234-5678"""
ASK = {
    "title": "봉사단 모집",
    "body_text": BODY,
    "board_label": "학사",
    "department": "학생복지팀",
    "posted_at": "2026-12-20",
}
FIRST = {
    "programs": [],
    "conditions": [],
    "details": [],
    "duties": [],
    "deadlines": [
        {
            "label": "신청",
            "kind": "apply",
            "starts_at": None,
            "ends_at": "2027-01-15",
            "time_zone": "",
            "is_dept_priority": False,
            "source": "body",
            "evidence_quote": "신청기간: 2027. 1. 15.까지",
        }
    ],
    "ended_quote": "",
    "benefit_text": "",
    "apply_method": "방문 제출",
    "eligibility_summary": "",
    "summary": "봉사단을 뽑습니다",
    "topics": ["봉사"],
    "purpose": "experience",
    "is_spam": False,
    "poster_number": 0,
    "left_out": [],
}


def _fact(slot: str, text: str, quote: str, number: int) -> dict:
    more = {"source": "body", "program": "", "replaces": ""}
    return {"slot": slot, "text": text, "quote": quote, "number": number, **more}


SECOND = {
    "conditions": [],
    "details": [_fact("paper", "신청서 1부", "제출서류: 신청서 1부", 1)],
    "duties": [],
    "deadlines": [],
    "nothing": [],
}


class FakeClient:
    """준비한 답을 차례로 준다. 답이 없으면 실패한다."""

    def __init__(self, *answers: dict) -> None:
        self._answers = list(answers)
        self.sent: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: object) -> SimpleNamespace:
        self.sent.append(kwargs)
        if not self._answers:
            raise RuntimeError("꺼짐")
        text = json.dumps(self._answers.pop(0), ensure_ascii=False)
        content = [SimpleNamespace(type="text", text=text)]
        return SimpleNamespace(stop_reason="end_turn", content=content)

    def told(self, call: int) -> str:
        return self.sent[call]["messages"][0]["content"][-1]["text"]


def _read(client: FakeClient, *, may: bool = True):
    reader = AnthropicNoticeAnalyzer("k", PiiRedactor(), GroundingValidator(), client=client)
    return reader.analyze(**ASK, may_ask_again=lambda: may)


def test_missing_papers_and_places_are_asked_once_more() -> None:
    client = FakeClient(FIRST, SECOND)
    result = _read(client)
    assert [c["output_config"]["format"]["schema"] for c in client.sent] == [SCHEMA, SECOND_SCHEMA]
    assert [d.text for d in result.eligibility.details] == ["신청서 1부"]
    assert [d.label for d in result.deadlines] == ["신청"]
    assert (result.summary, result.apply_method) == ("봉사단을 뽑습니다", "방문 제출")
    # 답도 까닭도 오지 않은 줄은 사람이 본다
    assert result.eligibility.unanswered == ("접수처: 복지관 202호",)
    assert result.eligibility.edition == READING_EDITION


def test_the_notice_is_wrapped_and_the_order_comes_last() -> None:
    client = FakeClient(FIRST, SECOND)
    _read(client)
    first, second = client.told(0), client.told(1)
    assert first.startswith("<notice>\n<title>봉사단 모집</title>\n<board>학사</board>")
    assert first.endswith("</notice>\n\n위 공지를 읽고 규칙대로 모든 칸을 채운다.")
    assert second.index("</notice>") < second.index("<answer>") < second.index("<unsaid>")
    assert second.rstrip().endswith("앞의 규칙과 같다.")
    assert "1234" not in first + second


def test_it_is_not_asked_again_without_budget() -> None:
    client = FakeClient(FIRST, SECOND)
    assert _read(client, may=False).eligibility.details == ()
    assert len(client.sent) == 1


def test_a_failed_second_question_keeps_the_first_answer() -> None:
    client = FakeClient(FIRST)
    result = _read(client)
    assert (len(client.sent), [d.label for d in result.deadlines]) == (2, ["신청"])
    broken = FakeClient(FIRST, {"details": [{"slot": "paper"}]})
    assert [d.label for d in _read(broken).deadlines] == ["신청"]


def test_contacts_in_the_second_answer_are_masked() -> None:
    contact = _fact("where", "담당 010-1234-5678", "담당 010-1234-5678", 2)
    result = _read(FakeClient(FIRST, {**SECOND, "details": [contact]}))
    assert [d.text for d in result.eligibility.details] == ["담당 [연락처]"]
    assert "1234" not in json.dumps(result.eligibility.to_dict(), ensure_ascii=False)


@pytest.mark.parametrize(("cap", "calls"), [("1", 1), ("2", 2)])
def test_the_second_question_counts_against_the_daily_cap(monkeypatch, cap, calls) -> None:
    for name, value in {"TESTING": "1", "ANTHROPIC_API_KEY": "k", "AI_DAILY_CALL_CAP": cap}.items():
        monkeypatch.setenv(name, value)
    reader = BudgetedNoticeAnalyzer(AppConfig.from_env())
    reader._backfill_cap = 0  # noqa: SLF001
    client = reader._claude._client = FakeClient(FIRST, SECOND)  # noqa: SLF001
    assert reader.analyze(**ASK).source == "anthropic"
    assert len(client.sent) == calls


def test_an_answer_without_details_is_an_older_edition() -> None:
    old = {k: v for k, v in FIRST.items() if k != "details"}
    assert _read(FakeClient(old), may=False).eligibility.edition == EDITION_WITHOUT_DETAILS
