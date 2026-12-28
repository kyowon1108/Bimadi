"""밖에서 미리 읽어 둔 답은 AI를 부르지 않고 쓰되, 지금의 원문과 견준다."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.adapters.ai.llm_analyzers import MISFIT_LIMIT, BudgetedNoticeAnalyzer
from app.adapters.ai.ready_readings import SEED, ReadyReading, ReadyReadings, reading_key
from app.config import AppConfig
from app.domain.attachment_order import telling_first
from app.domain.notice import NoticeAttachment
from app.domain.source_mark import source_mark

BODY = "모집 안내\n신청기간: 2027. 1. 4. ~ 1. 15.\n평점 3.0 이상인 재학생\n휴학생 제외"
ASK = {
    "title": "[장학] 새싹 장학생 모집",
    "body_text": BODY,
    "board_label": "학사",
    "department": "학생복지팀",
    "posted_at": "2026-12-20",
}
_FAMILY = "김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄"
_NAME = f"[{_FAMILY}][가-힣]{{2}}"
# `홍길동, 김철수 학생`이나 `홍길동(24)`
LOOKS_LIKE_A_STUDENT = re.compile(
    rf"(?<![가-힣]){_NAME}(?:\s*[,·]\s*{_NAME})+\s*(?:학생|학우)|(?<![가-힣]){_NAME}\s*\(\d\d\)"
)
MARK = source_mark(BODY, ["att-1"], ["img-0"])


def _answer() -> dict:
    def rule(text: str, quote: str, role: str = "must") -> dict:
        more = {"about": "other", "values": [], "when": "unsure", "program": ""}
        return {"text": text, "quote": quote, "source": "body", "role": role, **more}

    return {
        "is_spam": False,
        "poster_number": 0,
        "topics": ["장학금"],
        "purpose": "money",
        "summary": "새싹 장학생을 뽑습니다",
        "benefit_text": "",
        "apply_method": "신청서 제출",
        "eligibility_summary": "",
        "programs": [],
        "conditions": [
            rule("평점 3.0 이상 재학생", "평점 3.0 이상인 재학생"),
            rule("휴학생 제외", "휴학생 제외", "exclude"),
        ],
        "duties": [],
        "ended_quote": "",
        "deadlines": [
            {
                "label": "신청",
                "kind": "apply",
                "starts_at": "2027-01-04",
                "ends_at": "2027-01-15",
                "time_zone": "",
                "is_dept_priority": False,
                "source": "body",
                "evidence_quote": "신청기간: 2027. 1. 4. ~ 1. 15.",
            }
        ],
    }


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ANTHROPIC_API_KEY": "x"}


@pytest.fixture
def reader(tmp_path: Path, config: AppConfig):
    file = tmp_path / "readings.json"
    row = {"key": reading_key(ASK["title"], ASK["posted_at"]), "mark": MARK}
    row |= {"answer": _answer(), "days": 1, "rules": 2, "duties": 0, "pays": False}
    file.write_text(json.dumps([row]), encoding="utf-8")
    made = BudgetedNoticeAnalyzer(config, ready=ReadyReadings(file))
    asked: list[object] = []

    def create(**kw: object) -> SimpleNamespace:
        asked.append(kw)
        raise RuntimeError("AI를 불렀다")

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    assert made._claude is not None
    made._claude._client = client
    return made, asked


def test_a_ready_answer_is_used_without_asking(reader) -> None:
    made, asked = reader
    found = made.analyze(**ASK, attachment_texts=[], images=[], mark=MARK)
    assert asked == [] and found.source == "anthropic" and found.checked
    assert [c.text for c in found.eligibility.conditions] == ["평점 3.0 이상 재학생", "휴학생 제외"]
    assert found.deadlines[0].ends_at == "2027-01-15"
    assert made.analyze(**ASK, mark=MARK).deadlines == found.deadlines  # 두 번 써도 같다


@pytest.mark.parametrize(
    "added",
    [
        "\n→ 2027. 1. 22.까지 연장",
        "\n2차 신청기간: 2027. 2. 1. ~ 2. 12.",
        "\n교내장학금 수혜자는 신청할 수 없음",
        "\n정원이 차서 모집이 종료되었습니다",
    ],
)
def test_words_added_by_the_school_are_read_anew(reader, added: str) -> None:
    made, asked = reader
    mark = source_mark(BODY + added, ["att-1"], ["img-0"])
    assert not made.has_ready(ASK["title"], ASK["posted_at"], mark)
    made.analyze(**{**ASK, "body_text": BODY + added}, mark=mark)
    assert len(asked) == 1 and made._misfits == 0  # 바뀐 글은 우리 잘못으로 세지 않는다


def test_another_file_or_another_notice_is_read_anew(reader) -> None:
    made, asked = reader
    assert made.has_ready(" [장학]  새싹 장학생 모집", "2026-12-20T09:00", MARK)
    other_file = source_mark(BODY, ["att-2"], ["img-0"])
    more_pictures = source_mark(BODY, ["att-1"], ["img-0", "img-1"])
    for title, mark in (("다른 공지", MARK), (ASK["title"], other_file), (ASK["title"], ""),
                        (ASK["title"], more_pictures)):  # fmt: skip
        assert not made.has_ready(title, "2026-12-20", mark)
        made.analyze(**{**ASK, "title": title}, mark=mark)
    assert len(asked) == 4


def test_line_breaks_do_not_change_the_mark() -> None:
    hidden, shown = "제출: [이메일]로", "제출: a@kw.ac.kr로"
    assert source_mark(hidden, [], []) == source_mark(shown, [], [])
    assert source_mark("모집 안내\n1. 4.", [], []) == source_mark("모집안내 1. 4.", [], [])


def test_nothing_happens_without_a_file(tmp_path: Path) -> None:
    empty = ReadyReadings(tmp_path / "none.json")
    assert empty.find("제목", "2026-12-20", "") is None and empty.edition == ""
    key = reading_key("홍길동 학생 수상", "2026-12-20T10:00")
    assert key == reading_key("홍길동학생수상", "2026-12-20") and "홍" not in key


def test_a_day_that_never_passed_does_not_count_as_a_change() -> None:
    ready = ReadyReading({}, "", days=2, rules=5)
    assert ready.still_fits(2, 5) and ready.still_fits(3, 3)
    assert not ready.still_fits(1, 5) and not ready.still_fits(2, 2)


def test_our_own_mistake_does_not_turn_into_many_calls(reader) -> None:
    """원문은 그대로인데 답이 통과하지 못하면 우리가 틀린 것이다."""
    made, asked = reader
    answer = made._ready.find(ASK["title"], ASK["posted_at"], MARK).answer
    for broken in ({**answer, "deadlines": None}, {**answer, "conditions": ["글자"]}):
        made._ready._answers = {
            reading_key(ASK["title"], ASK["posted_at"]): ReadyReading(broken, MARK, 1, 2)
        }
        for _ in range(15):
            assert made.analyze(**ASK, mark=MARK).source == "rule"
    assert len(asked) == MISFIT_LIMIT


@pytest.mark.skipif(not SEED.exists(), reason="미리 읽은 답이 없다")
def test_every_ready_answer_has_its_shape_and_no_names() -> None:
    rows = json.loads(SEED.read_text(encoding="utf-8"))
    assert len(rows) == len({r["key"] for r in rows})
    needed = set(_answer())
    for row in rows:
        told = json.dumps(row, ensure_ascii=False)
        assert needed <= set(row["answer"]) and len(row["mark"]) == 16, row["key"]
        assert set(row) == {"key", "mark", "days", "rules", "duties", "pays", "answer"}
        assert not re.search(r"01[016789][-. ]?\d{3,4}[-. ]?\d{4}", told), row["key"]
        assert not re.search(r"[\w.+-]+@[\w-]+\.\w", told), row["key"]  # 학교 메일도 넣지 않는다
        assert not LOOKS_LIKE_A_STUDENT.search(told), row["key"]


def test_the_outline_is_read_before_the_forms() -> None:
    names = [
        "[서식1] 지원서.hwpx",
        "[서식2] 이력서.hwpx",
        "붙임3.pdf",
        "모집요강 및 지원서.hwpx",
        "2027학년도 신입생 모집요강(안내용).hwpx",
    ]
    files = [
        NoticeAttachment(id=n, filename=n, file_ext="hwpx", source_url="", page_url="")
        for n in names
    ]
    assert [a.filename for a in telling_first(files)] == [*names[3:], names[2], *names[:2]]


def test_an_answer_that_lost_something_does_not_erase_the_old_value(reader) -> None:
    made, _ = reader
    ready = made._ready.find(ASK["title"], ASK["posted_at"], MARK)
    for less in ({"rules": 3}, {"duties": 1}, {"pays": True}):
        made._ready._answers = {reading_key(ASK["title"], ASK["posted_at"]): replace(ready, **less)}
        found = made.analyze(**ASK, mark=MARK)
        assert found.source == "anthropic" and not found.checked


def test_a_moved_dot_or_wave_changes_the_mark() -> None:
    def mark(text: str) -> str:
        return source_mark(text, [], [])

    assert mark("~ 1. 22.") != mark("~ 12. 2.")
    assert mark("~ 2027. 1. 8.") != mark("2027. 1. 8. ~")
    assert mark("2027. 1. 8. ∼ 1. 9.") == mark("2027.1.8 ~ 1.9.")
