from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from app.adapters.ai.grounding import GroundingValidator, normalize_moment
from app.adapters.ai.image_prep import MAX_TILES, TILE_HEIGHT, split_poster
from app.adapters.ai.llm_analyzers import AnthropicNoticeAnalyzer, BudgetedNoticeAnalyzer
from app.adapters.ai.redactor import PiiRedactor
from app.adapters.db.connection import SqliteManager
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.config import AppConfig
from app.domain.attachment_order import CUT_NOTE
from app.domain.notice import DeadlineKind
from app.domain.spam import looks_like_ad


def _png(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


def _deadline(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "label": "신청",
        "kind": "apply",
        "starts_at": None,
        "ends_at": "2027-01-15",
        "time_zone": "",
        "is_dept_priority": False,
        "source": "body",
        "evidence_quote": "신청 기간: ~ 1월 15일",
    }
    return base | changes


class FakeClient:
    """Anthropic 클라이언트 대신 쓴다. 보낸 요청을 기록하고 정한 답을 돌려준다."""

    def __init__(self, deadlines: list[dict], stop_reason: str = "end_turn", **fields: object):
        answer = {
            "is_spam": False,
            "poster_number": 0,
            "topics": [" 재단 장학금 ", "재단 장학금", ""],
            "purpose": "money",
            "summary": "장학생 모집",
            "benefit_text": "학기별 150만원",
            "apply_method": "이메일",
            "eligibility_summary": "2~3학년",
            "programs": [],
            "conditions": [],
            "duties": [],
            "ended_quote": "",
            "deadlines": deadlines,
        } | fields
        self.sent: list[dict] = []
        self._reply = SimpleNamespace(
            stop_reason=stop_reason,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=json.dumps(answer, ensure_ascii=False)),
            ],
        )
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: object) -> SimpleNamespace:
        self.sent.append(kwargs)
        return self._reply


def _analyze(client: FakeClient, body: str, images: list[tuple[str, bytes]] | None = None):
    analyzer = AnthropicNoticeAnalyzer("k", PiiRedactor(), GroundingValidator(), client=client)
    return analyzer.analyze(
        title="장학생 모집",
        body_text=body,
        board_label="장학",
        department="학생복지팀",
        posted_at="2026-12-20",
        images=images,
    )


def test_sonnet_reads_every_deadline_that_the_text_supports() -> None:
    client = FakeClient(
        [
            _deadline(),
            _deadline(label="서류 제출", kind="document", ends_at="2027-01-20T18:00"),
            _deadline(label="지어낸 날짜", ends_at="2027-03-03"),
        ]
    )
    result = _analyze(client, "신청 기간: ~ 1월 15일, 서류 제출 1월 20일 18:00")
    assert [(d.label, d.kind, d.ends_at) for d in result.deadlines] == [
        ("신청", DeadlineKind.APPLY, "2027-01-15"),
        ("서류 제출", DeadlineKind.DOCUMENT, "2027-01-20T18:00"),
    ]
    assert result.source == "anthropic"
    assert result.topics == ("재단 장학금",)
    assert client.sent[0]["model"] == "claude-sonnet-5-6"


def test_named_deadline_stays_a_deadline_without_the_word_apply() -> None:
    leave = _deadline(label="창업휴학", ends_at="2027-01-22", evidence_quote="1. 18. ~ 1. 22.")
    result = _analyze(FakeClient([leave]), "창업휴학 2027. 1. 18.(월) ~ 1. 22.(금)")
    assert [(d.label, d.kind) for d in result.deadlines] == [("창업휴학", DeadlineKind.APPLY)]


def test_poster_date_is_kept_only_when_a_poster_was_sent() -> None:
    from_poster = [_deadline(source="image", evidence_quote="신청 1.15까지")]
    with_poster = _analyze(FakeClient(from_poster), "", [("image/png", _png(900, 1200))])
    assert [(d.ends_at, d.from_image) for d in with_poster.deadlines] == [("2027-01-15", True)]
    assert _analyze(FakeClient(from_poster), "본문에는 날짜가 없다").deadlines == ()


def test_private_contacts_do_not_leave_the_server() -> None:
    client = FakeClient([], apply_method="010-1234-5678로 문자")
    result = _analyze(client, "문의 xxxx@gmail.com 010-1234-5678, 제출 yyyy@kw.ac.kr")
    sent = json.dumps(client.sent[0]["messages"], ensure_ascii=False)
    assert "gmail.com" not in sent and "1234" not in sent
    assert "yyyy@kw.ac.kr" in sent
    assert result.apply_method == "[연락처]로 문자"


def test_long_poster_is_split_without_losing_the_end() -> None:
    tiles = split_poster(_png(1000, TILE_HEIGHT * 2))
    sizes = [Image.open(io.BytesIO(t)).size for t in tiles]
    assert len(tiles) == 3 and all(w == 1000 and h <= TILE_HEIGHT for w, h in sizes)
    assert len(split_poster(_png(1000, 11_000))) == MAX_TILES
    assert split_poster(b"not an image") == [] and split_poster(_png(10, 10)) == []


def test_a_cut_attachment_always_says_there_is_more() -> None:
    """자른 글에 적은 말이 다시 잘려 사라지지 않는다."""
    limit = AnthropicNoticeAnalyzer.attachment_limit
    analyzer = AnthropicNoticeAnalyzer(
        "k", PiiRedactor(), GroundingValidator(), client=FakeClient([])
    )  # type: ignore[arg-type]
    for length in (limit - 5, limit, limit + 4_000):
        read = f"{'가' * length}\n{CUT_NOTE}"
        prompt, source = analyzer._build_user_prompt("제목", "", "", "", "", [("요강.txt", read)])
        assert CUT_NOTE in prompt and CUT_NOTE in source
        assert source.count("가") <= limit
    prompt, _ = analyzer._build_user_prompt("제목", "", "", "", "", [("요강.txt", "가" * limit)])
    assert CUT_NOTE not in prompt


def test_unusable_answer_falls_back_to_rules(monkeypatch) -> None:
    monkeypatch.setenv("TESTING", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    chain = BudgetedNoticeAnalyzer(AppConfig.from_env())
    assert chain.ai_enabled
    chain._claude._client = FakeClient([], stop_reason="refusal")  # noqa: SLF001
    result = chain.analyze(
        title="국가장학금 신청 안내",
        body_text="신청 기간: 2027년 1월 7일까지",
        board_label="장학",
        department="학생복지팀",
        posted_at="2026-12-20",
    )
    assert result.source == "rule"


def test_ads_on_school_boards_are_recognised() -> None:
    assert looks_like_ad("【라인HNK5577】 병영면 스웨디시 방문 마사지 안내")
    for title in (
        "2027년 우양재단 신규 장학생 모집",
        "2027년도 온라인 달력 사용 안내",
        "온라인2027 특강 수강 신청",
        "음악테라피 비교과 프로그램 모집",
        "급전 설비 점검에 따른 정전 안내",
        "학생휴게실 안마의자 설치 안내",
    ):
        assert not looks_like_ad(title)
    assert _analyze(FakeClient([], is_spam=True), "방문 케어 예약 문의").is_spam


def test_only_real_dates_become_deadlines() -> None:
    assert normalize_moment("2027-01-15T24:00") == "2027-01-15T23:59"
    assert normalize_moment("2027-01-15") == "2027-01-15"
    for bad in ("추후 별도 공지 예정", "2027-02-30", "2027-1-5", "2027-01-15T25:10", "", None):
        assert normalize_moment(bad) is None
    vague = [_deadline(source="image", ends_at="추후 별도 공지 예정")]
    assert _analyze(FakeClient(vague), "", [("image/png", _png(900, 900))]).deadlines == ()


def test_print_size_poster_is_still_read() -> None:
    out = io.BytesIO()
    Image.new("RGB", (4961, 7016), "white").save(out, "JPEG")
    assert split_poster(out.getvalue())


def test_daily_cap_survives_a_restart(tmp_path) -> None:
    def fresh() -> SqliteDailyCounter:
        db = SqliteManager(tmp_path / "a.db")
        db.initialize()
        return SqliteDailyCounter(db)

    assert [fresh().take("ai", "2026-12-26", 2) for _ in range(3)] == [True, True, False]
    assert fresh().take("ai", "2026-12-27", 2)


def test_poster_choice_points_at_the_original_image() -> None:
    images = [("image/png", _png(900, TILE_HEIGHT * 2)), ("image/png", _png(900, 900))]
    client = FakeClient([], poster_number=2)
    assert _analyze(client, "", images).poster_index == 1
    labels = [b["text"] for b in client.sent[0]["messages"][0]["content"] if b["type"] == "text"]
    assert labels[:2] == ["이미지 1", "이미지 2"]
    assert _analyze(FakeClient([], poster_number=9), "", images).poster_index == -1
    assert _analyze(FakeClient([], poster_number=1), "글만 있다").poster_index == -1


def test_the_ai_library_waits_until_it_is_asked(tmp_path: Path) -> None:
    """켜는 동안에는 불러오지 않는다. 비용을 세는 손잡이로 감싸도 그렇고, 한 번만 만든다."""
    code = """
import sys
from app.config import AppConfig
from app.container import AppContainer
c = AppContainer(AppConfig.from_env())
assert c.analyzer.ai_enabled
assert "anthropic" not in sys.modules
client = c.analyzer._claude._client._client
assert client.beta is client.beta and callable(client.beta.messages.create)
assert "anthropic" in sys.modules
"""
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "DATA_DIR": str(tmp_path),
            "ANTHROPIC_API_KEY": "sk-test",
            "SYNC_ENABLED": "false",
        },
    )
    assert done.returncode == 0, done.stderr[-800:]
