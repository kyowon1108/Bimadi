"""재수강 답 카드. 읽어 온 규정에 적힌 것만 답하고, 물음이 다르거나 근거가 없으면 답하지 않는다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from app.adapters.crawler.politeness_gate import ServerPolitenessGate
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.connection import SqliteManager
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.db.rule_repository import SqliteRuleRepository
from app.domain import school_rules
from app.domain.school_rules import read_question
from app.domain.search import build_search
from app.services._sync_support import StreamFetchResult
from app.services.rule_reader import RuleReader

# 2026-12-26에 읽은 원문에서 재수강과 앞뒤 조만 옮긴 것
LAW_PAGE = """
제 46 조 (이수학점) ④ 학업성적 관리를 위하여 이미 이수한 과목 중 일부를 재수강할 수 있다.
⑤ 제4항에도 불구하고 폐지가 된 과목에 한하여 취득학점 포기를 할 수 있다.
제 46 조의3 (군복무기간 중 취득학점 인정) 최대 12학점 이내에서 인정한다.
제 46 조의4 (재수강 이수학점 인정) C+이하 성적을 취득한 과목 중 동일과목 또는 학과에서 동일과목으로
인정하는 교과목을 2회에 한하여 재수강할 수 있다. 단 재학 중 최대 8과목까지 가능하다.
제 46 조의5 (고교-대학 연계 심화과정(UP) 이수학점 인정) 세부사항은 따로 정한다.
제 54 조의 2 (재수강 과목의 성적표기 방법) ① 재수강으로 취득한 성적이 재수강 이전 성적보다 낮더라도
가장 최근에 이수한 성적 및 학점만을 취득한 것으로 인정한다.<개정 2025. 12. 17.>
제 55 조 (출석의무) 4분의 1 이상 결석한 과목은 인정하지 않는다.
"""
ENROLL_PAGE = """
제 9 조 (중복수강) 이미 수강 이수하여 학점을 취득한 과목은 수강신청 할 수 없다. 단, C+이하 성적을
취득한 과목 중 동일과목으로 인정하는 교과목을 2회에 한하여 재수강할 수 있다.
단 재학 중 최대 8과목까지 가능하다.
제10조 <삭 제>
"""
GUIDE_PAGE = """
재수강제도 신설 및 실시 1) 2015학년도 1학기부터 본교에 재수강제도를 신설함.
3) 재수강 조건 : C+ 이하 교과목 중 동일과목(으로 인정하는) 교과목을 2회에 한하여 재수강 가능
4) 재수강 제한범위 : 재학 중 최대 8과목(단 F 또는 NP 학점은 과목 수에서 제외)
5) 취득 성적 제한 : 재수강 후 취득 성적 제한 없음(2026학년도 1학기부터 적용)
6) 재수강한 과목의 표기방법 : 기 이수한 과목에 ‘R’(Retake)로 표기함.
재수강 불가 과목의 취득학점 포기제도 안내 3) 재학 중 최대 6학점
성적열람 안내
"""
OFFICE_PAGE = """
교육지원팀 02-940-5024 xxxx@kw.ac.kr 홍길동 과장 • 성적 및 재수강 관리 업무 • 유고결석 업무
교육지원팀 02-940-5022 yyyy@kw.ac.kr 김철수 과장 • 수업 및 수강신청 관리 교육지원팀 02-940-5023
"""
NOON = 1_798_254_000.0  # 2026-12-26 12:00 KST


class School:
    """규정 서버 흉내. 쪽을 바꾸거나 끊을 수 있다."""

    def __init__(self) -> None:
        self.pages = {"law": LAW_PAGE, "enroll": ENROLL_PAGE, "guide": GUIDE_PAGE}
        self.pages["office"] = OFFICE_PAGE
        self.down = False
        self.blocked = False
        self.new_look = False
        self.asked: list[str] = []

    def __call__(self, url: str) -> StreamFetchResult:
        self.asked.append(url)
        if self.blocked:
            return StreamFetchResult(status="broken", reason="http_403")
        if self.down:
            return StreamFetchResult(status="broken", reason="http_500")
        seq = url.split("SEQ=")[1].split("&")[0] if "SEQ=" in url else ""
        if "lawFullView" in url:
            page = "새 화면" if self.new_look else f"goPage('SEQ={seq}&SEQ_HISTORY=900')"
        elif "lawFullContent" in url:
            page = self.pages["law" if seq == "21" else "enroll"]
        else:
            page = self.pages["guide" if "bachelor_info05" in url else "office"]
        body = f"<p>{page.replace('<', '&lt;')}</p>".encode()
        return StreamFetchResult(status="ok", content=body, content_type="text/html")


class Setup:
    def __init__(self, path: Path) -> None:
        self.time = NOON
        self.school = School()
        db = SqliteManager(path / "rules.db")
        self.repo = SqliteRuleRepository(db)
        gate = ServerPolitenessGate(db, time_fn=lambda: self.time, sleep_fn=self._sleep)
        self.cited: set[int] = set()
        self.editions = SqliteQuestionRepository(db)
        self.reader = RuleReader(
            self.repo,
            AllowlistedUrlGuard(),
            gate,
            counter=SqliteDailyCounter(db),
            editions=self.editions,
            cited=lambda: self.cited,
            fetch=self.school,
            now=lambda: self.time,
        )

    def _sleep(self, seconds: float) -> None:
        self.time += seconds

    def read_all(self) -> None:
        for _ in range(8):
            self.reader.step()
            self.time += 31


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    made = Setup(tmp_path)
    made.read_all()
    return made


@pytest.fixture
def ask(setup: Setup) -> Callable[[str], school_rules.RuleAnswer | None]:
    return setup.reader.answer


@pytest.mark.parametrize("grade", ["A+", "A0", "B+", "B0", "b0", "BO", "비제로", "B"])
def test_b0_and_above_cannot_be_retaken(ask, grade: str) -> None:
    found = ask(f"{grade} 재수강")
    assert found.verdict == "no" and found.conclusion == "C+ 이하만 재수강할 수 있어요"
    assert [s.title for s in found.sources] == ["학칙 제46조의4", "수강신청 규정 제9조"]


@pytest.mark.parametrize("grade", ["C+", "C0", "D+", "D0", "F", "C", "시쁠", "씨제로"])
def test_c_plus_and_below_can_be_retaken(ask, grade: str) -> None:
    assert ask(f"{grade} 재수강 되나요?").verdict == "yes"


@pytest.mark.parametrize(
    "query", ["F 재수강 8과목", "np 재수강 몇 과목", "재수강 8과목에 F도 들어감"]
)
def test_sources_that_disagree_give_no_verdict(ask, query: str) -> None:
    found = ask(query)
    assert found.verdict == "conflict"
    assert [(f.label, f.value) for f in found.facts] == [
        ("학칙 제46조의4", "재학 중 8과목까지"),
        ("성적평가 안내", "F·NP는 8과목에서 제외"),
    ]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("재수강", "retake"),
        ("재수강 조건", "retake"),
        ("B0 이하 재수강", "retake"),
        ("B0 C+ 재수강", "retake"),
        # 재수강해서 받을 성적을 묻는 말일 수 있다
        ("재수강 A+", "retake"),
        ("재수강 B+", "retake"),
        ("재수강 에이쁠", "retake"),
        ("재수강하면 B0까지", "retake"),
        ("A+ 되나요 재수강하면", "retake"),
        ("A+ 재수강 성적", "retake"),
        ("A+ 재수강 성적 가능", "retake"),
        ("B0 재수강 점수 되나요", "retake"),
        ("A+ 재수강하고 되나요", "retake"),
        ("A+ 되나 재수강이면", "retake"),
        ("B0 받은 과목 재수강 되나요", "retake-grade"),
        ("재수강 과목 성적 상한", "retake-cap"),
        ("A+ 받나요 재수강", "retake"),
        ("A+까지 재수강 가능", "retake"),
        ("재수강 횟수 상한", "retake-limit"),
        ("재수강 과목 수 상한", "retake-limit"),
        ("재수강 몇 번 상한", "retake-limit"),
        ("F 재수강 몇 번까지", "retake-limit"),
        ("F 재수강 두번 가능", "retake-limit"),
        ("재수강 최대 성적", "retake-cap"),
        ("재수강 몇 번까지", "retake-limit"),
        ("재수강 성적 상한", "retake-cap"),
        ("재수강하면 성적 몇까지 받음?", "retake-cap"),
    ],
)
def test_other_retake_questions(ask, query: str, expected: str) -> None:
    assert ask(query).id == expected


@pytest.mark.parametrize(
    "query",
    [
        "",
        "수강신청",
        "NP 재수강",
        "재수강 신청 기간",
        "계절학기 재수강",
        "대학원 재수강",
        "컴퓨팅사고 재수강",
        "F 받은 교양 재수강 안해도 되나요",
        "C+ 재수강 안 해도 돼",
        "F 재수강 필수",
        "F 재수강 안하면",
        "재수강 F 제외",
        "재수강 F 학점 포함",
        "F 재수강 성적 최대",
        "2026학년도 2학기 학부 재수강 불가 과목의 취득학점 포기 안내",
    ],
)
def test_a_different_question_gets_no_answer(ask, query: str) -> None:
    assert read_question(query) is None and ask(query) is None


def test_answer_follows_the_rule_when_it_changes(setup: Setup) -> None:
    for name in ("law", "enroll", "guide"):
        page = setup.school.pages[name]
        page = page.replace("C+이하", "B0이하").replace("C+ 이하", "B0 이하")
        setup.school.pages[name] = page.replace("2회", "3회").replace("8과목", "6과목")
    setup.time += 86400
    setup.read_all()
    found = setup.reader.answer("B0 재수강")
    assert found is not None and found.verdict == "yes"
    assert [f.value for f in found.facts] == ["3회까지", "6과목까지"]
    assert found.to_dict()["checked_on"] == "2026-12-27"


def test_sources_with_different_grades_give_no_verdict(setup: Setup) -> None:
    setup.school.pages["law"] = LAW_PAGE.replace("C+이하", "B0이하")
    setup.time += 86400
    setup.read_all()
    found = setup.reader.answer("B0 재수강")
    assert found is not None and found.verdict == "conflict"
    assert found.facts[0].value == "B0 이하" and found.facts[1].value == "C+ 이하"


@pytest.mark.parametrize(
    ("page", "old", "new", "query"),
    [
        ("law", "C+이하 성적", "C+ 미만 성적", "C+ 재수강"),  # 학칙에서만 기준을 못 읽는다
        ("law", "C+이하 성적", "C+이하(전공필수는 B0이하) 성적", "B0 재수강"),
        ("guide", "2026학년도 1학기부터 적용", "2028학년도 1학기부터 적용", "재수강 성적 상한"),
        ("guide", "부터 적용)", "부터 적용, 2026학년도 2학기부터 A0 상한)", "재수강 성적 상한"),
        ("guide", "부터 적용)", "부터 적용, 단 교양과목은 A0까지)", "재수강 성적 상한"),
        ("law", "8과목까지 가능하다.", "8과목까지 가능하다. 다만 F는 할 수 없다.", "F 재수강"),
        (
            "law",
            "8과목까지 가능하다.",
            "8과목까지 가능하다. 전공필수 과목은 B0 성적도 할 수 있다.",
            "전필 B0 재수강",
        ),
        ("law", "8과목까지 가능하다.", "8과목까지 가능하다(2028학년도부터 적용).", "C0 재수강"),
        ("law", "2회에 한하여", "학기당 2회에 한하여", "재수강 몇 번"),
        ("enroll", "2회에 한하여 재수강할", "3회까지 재수강할", "재수강 몇 번"),
        ("guide", "재수강제도 신설 및 실시", "재수강 안내", "F 재수강"),
        ("guide", "6) 재수강한", "6) 재수강 불가 : F 학점 7) 재수강한", "F 재수강"),
        ("law", "8과목까지 가능하다.", "8과목까지 가능하다.<단, F 성적은 제외한다>", "F 재수강"),
        (
            "law",
            "제 55 조",
            "제 54 조의 3 (재수강 특례) 전공필수는 B0 성적도 재수강할 수 있다. 제 55 조",
            "B0 재수강",
        ),
        ("law", "8과목까지 가능하다.", "8과목까지 가능하다.<개정 2028. 3. 1.>", "C0 재수강"),
    ],
)
def test_no_answer_when_a_source_is_unclear(
    setup: Setup, page: str, old: str, new: str, query: str
) -> None:
    assert old in setup.school.pages[page]
    setup.school.pages[page] = setup.school.pages[page].replace(old, new)
    setup.time += 86400
    setup.read_all()
    assert setup.reader.answer(query) is None


def test_limits_that_differ_are_shown_side_by_side(setup: Setup) -> None:
    law = LAW_PAGE.replace("재학 중 최대 8과목", "재학 중 최대 6과목")
    setup.school.pages["law"] = law
    setup.time += 86400
    setup.read_all()
    found = setup.reader.answer("재수강 몇 과목까지")
    assert found is not None and found.verdict == "conflict"
    assert [f.value for f in found.facts] == ["6과목까지", "8과목까지", "8과목까지"]


def test_article_is_taken_from_the_body_not_the_appendix() -> None:
    page = "제46조의4(재수강 이수학점 인정) 제47조(성적)에 따라 2회에 한하여 재수강할 수 있다."
    assert school_rules.find_article(page, "회에 한하여 재수강") == ("제46조의4", page)
    old = "제2조(재수강 경과조치) 2회에 한하여 재수강할 수 있다."
    moved = f"제46조의4(재수강 이수학점 인정) 제3회까지 할 수 있다. 부 칙 <2027. 1. 1.> {old}"
    assert school_rules.find_article(moved, "회에 한하여 재수강") is None


def test_guide_without_a_known_end_is_not_kept(setup: Setup) -> None:
    setup.school.pages["guide"] = GUIDE_PAGE.replace(
        "성적열람 안내", "담당 홍길동 xxxx@gmail.com 010-1234-5678"
    )
    setup.time += 86400
    setup.read_all()
    assert "guide" not in setup.repo.all()


def test_a_missing_article_is_not_asked_again_that_day(setup: Setup) -> None:
    setup.school.pages["law"] = "제1조(목적) 이 학칙은 따로 정한다."
    setup.time += 43200  # 다음 날 0시부터 스무 시간
    setup.school.asked.clear()
    for _ in range(40):
        setup.reader.step()
        setup.time += 1800
    assert len([u for u in setup.school.asked if u.endswith("SEQ=21")]) == 1


def test_a_dead_server_is_asked_less_and_less(setup: Setup) -> None:
    setup.school.down = True
    setup.time += 86400
    setup.school.asked.clear()
    for _ in range(48):
        setup.reader.step()
        setup.time += 1800
    guide = [u for u in setup.school.asked if "bachelor_info05" in u]
    assert 5 <= len(guide) <= 9


@pytest.mark.parametrize("change", ["down", "new_look"])
def test_twenty_rules_do_not_multiply_requests_to_a_failing_server(
    setup: Setup, change: str
) -> None:
    setattr(setup.school, change, True)
    setup.cited = set(range(300, 320))
    setup.time += 86400
    setup.school.asked.clear()
    for _ in range(2880):  # 하루 동안 30초마다
        setup.reader.step()
        setup.time += 30
    assert sum("rule.kw.ac.kr" in u for u in setup.school.asked) <= 9


def test_guide_without_the_exclusion_is_not_called_a_conflict(setup: Setup) -> None:
    guide = GUIDE_PAGE.replace("(단 F 또는 NP 학점은 과목 수에서 제외)", "")
    setup.school.pages["guide"] = guide + "NP 과목은 학점포기 대상이 아님"
    setup.time += 86400
    setup.read_all()
    found = setup.reader.answer("F 재수강")
    assert found is not None and [f.value for f in found.facts] == ["2회까지", "8과목까지"]
    assert setup.reader.answer("F 재수강 8과목") is None


def test_no_answer_when_the_article_is_gone(setup: Setup) -> None:
    setup.school.pages["law"] = LAW_PAGE.replace("2회에 한하여", "")
    setup.time += 86400
    setup.read_all()
    assert setup.reader.answer("B0 재수강") is None


def test_a_dead_server_keeps_the_old_date_and_then_the_card_goes(setup: Setup) -> None:
    setup.school.down = True
    setup.time += 86400
    setup.read_all()
    found = setup.reader.answer("B0 재수강")
    assert found is not None and found.to_dict()["checked_on"] == "2026-12-26"
    setup.time += 31 * 86400
    assert setup.reader.answer("B0 재수강") is None


def test_each_source_is_read_once_a_day(setup: Setup) -> None:
    asked = len(setup.school.asked)
    assert asked == 6  # 규정 두 개는 판 번호와 본문, 안내 두 쪽
    setup.read_all()
    assert len(setup.school.asked) == asked


def test_editions_of_cited_rules_are_checked_every_four_days(setup: Setup) -> None:
    setup.school.asked.clear()
    setup.cited = {21, 95, 114}
    setup.read_all()
    assert len(setup.school.asked) == 2  # 학칙(21)의 판 번호는 재수강 규정을 읽을 때 이미 봤다
    assert setup.editions.editions()[95] == (900, "2026-12-26")
    setup.school.asked.clear()
    setup.time = NOON + 86400 * 2
    setup.read_all()
    assert not any("SEQ=95" in url for url in setup.school.asked)
    setup.time = NOON + 86400 * 4
    setup.read_all()
    assert sum("SEQ=95" in url for url in setup.school.asked) == 1


def test_only_the_office_number_is_kept(setup: Setup) -> None:
    office = setup.repo.all()["office"]
    assert (office.title, office.text) == ("교육지원팀", "02-940-5022")
    kept = " ".join(t.text + t.title for t in setup.repo.all().values())
    assert "홍길동" not in kept and "@" not in kept


def test_checked_on_is_the_oldest_of_the_sources(setup: Setup) -> None:
    texts = setup.repo.all()
    texts["enroll"] = replace(texts["enroll"], checked_on="2026-12-01")
    found = school_rules.answer("B0 재수강", texts)
    assert found is not None and found.to_dict()["checked_on"] == "2026-12-01"


def test_answered_question_still_finds_notices_about_retaking() -> None:
    reader = build_search({"a": {"title": "재수강 신청 안내"}}).reader
    assert reader.read("B0 재수강").words == ("재수강",)
    assert reader.read("재수강 신청").words == ("재수강", "신청")


def test_a_blocked_server_rests_for_everyone(setup: Setup) -> None:
    setup.time += 86400
    setup.school.asked.clear()
    setup.school.blocked = True
    setup.read_all()
    assert len(setup.school.asked) == 2  # 서버 두 곳에 한 번씩만 묻고 쉰다
