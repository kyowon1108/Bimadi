"""다음 학기의 공고가 나오면 답의 날짜와 주소를 스스로 채운다. 분명하지 않으면 채우지 않는다."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.db.repositories import NoticeSyncState
from app.adapters.question_source import FAQ, LINKS
from app.domain.next_date import NextDate, Unsure, next_date
from app.domain.notice import DeadlineSpec, Notice
from app.domain.passing_lines import PassingLine, Refill, lines_on
from app.domain.periods import When
from app.domain.term import Term
from app.seed.passing_lines import passing_lines
from tests.support.notices import due, read_notice, store

KST = ZoneInfo("Asia/Seoul")
SPRING, FALL = Term(2027, 1), Term(2027, 2)
RULE = When(notice="휴학 일정", deadline="일반휴학", calendar="휴학신청")
BACK_TITLE = "2027학년도 2학기 복학 일정 및 절차 안내 공고"
BACK_RULE = When(notice="복학 일정", deadline="복학 신청", calendar="복학신청")
TITLE = "2027학년도 2학기 휴학 일정 및 절차 안내 공고"
QUOTE = "일반휴학 | 인터넷 신청 | 2027.08.09.(월) 0시 ~ 2027.08.31.(화) 24시"
BODY = (
    f"휴학 안내\n일반휴학\n인터넷 신청\n{QUOTE.split('| ')[2]}\n군입휴학 2027.06.22. ~ 2027.09.20."
)
DAY = due("일반휴학 인터넷 신청", "2027-08-31T23:59", "2027-08-09T00:00", quote=QUOTE)
ARMY = due("군입휴학 신청", "2027-09-20", "2027-06-22", quote="군입휴학 2027.06.22. ~ 2027.09.20.")


def _notice(*days: DeadlineSpec, **more: object) -> Notice:
    usual = {"title": TITLE, "posted": "2027-06-22", "body_text": BODY}
    kept = usual | more
    title, posted = str(kept.pop("title")), str(kept.pop("posted"))
    return read_notice("fall", title, *(days or (DAY, ARMY)), posted=posted, **kept)


def _find(*notices: Notice, today: date = date(2027, 7, 1), whole: bool = True):
    return next_date(RULE, SPRING, notices, today, lambda n: n.body_text if whole else "")


def _why(*notices: Notice, **more: object) -> str:
    found = _find(*notices, **more)  # type: ignore[arg-type]
    assert isinstance(found, Unsure)
    return found.why


def test_the_next_term_is_read_from_the_notice() -> None:
    found = _find(_notice())
    assert isinstance(found, NextDate)
    assert (found.term, found.starts_on, found.ends_on) == (
        FALL,
        date(2027, 8, 9),
        date(2027, 8, 31),
    )
    assert (found.notice_id, found.url) == ("fall", "https://www.kw.ac.kr/fall")
    assert found.write("{term} 신청은 {dots}이에요.") == (
        "2027학년도 2학기 신청은 2027.8.9.~8.31.이에요."
    )


@pytest.mark.parametrize(
    ("ends_on", "days", "from_until", "short", "dots"),
    [
        (
            (2027, 8, 31),
            "2027년 8월 9일~31일",
            "8월 9일부터 8월 31일까지",
            "8월 9일~8월 31일",
            "8.31.",
        ),
        (
            (2027, 9, 3),
            "2027년 8월 9일~9월 3일",
            "8월 9일부터 9월 3일까지",
            "8월 9일~9월 3일",
            "9.3.",
        ),
    ],
)
def test_every_way_an_answer_writes_a_period(ends_on, days, from_until, short, dots) -> None:
    one = NextDate(FALL, date(2027, 8, 9), date(*ends_on))
    assert one.write("{days}|{from_until}|{short}|{dots}") == (
        f"{days}|{from_until}|{short}|2027.8.9.~{dots}"
    )
    winter = NextDate(Term(2028, 1), date(2027, 12, 22), date(2028, 1, 14))
    assert (
        winter.write("{days}|{dots}") == "2027년 12월 22일~2028년 1월 14일|2027.12.22.~2028.1.14."
    )


def test_nothing_to_fill_is_not_a_trouble() -> None:
    june = date(2027, 6, 30)
    assert _find(today=june) is None
    others = [
        _notice(title=TITLE.replace("2학기", "1학기")),  # 이미 답에 적힌 학기다
        _notice(title="휴학 일정 및 절차 안내 공고"),  # 어느 학기인지 모른다
        _notice(source_board="dept-biz"),  # 학과가 옮겨 실은 글이다
        _notice(title=f"{TITLE} 결과 발표"),
        _notice(title=f"[외국인 유학생] {TITLE}"),
    ]
    assert [_find(n, today=june) for n in others] == [None] * len(others)
    assert _find(_notice(), today=date(2027, 8, 31)) is not None
    assert _find(_notice(), today=date(2027, 9, 1)) is None  # 그 학기도 지났다


@pytest.mark.parametrize(
    ("days", "more", "why"),
    [
        ((ARMY,), {}, "해당 마감 없음"),
        ((DAY, replace(DAY, label="일반휴학 방문 신청")), {}, "해당 마감 둘 이상"),
        ((replace(DAY, starts_at=None),), {}, "시작일 또는 종료일 없음"),
        ((replace(DAY, from_image=True),), {}, "근거 문장 원문에 없음"),
        ((DAY,), {"body_text": "휴학 안내"}, "근거 문장 원문에 없음"),
        ((replace(DAY, evidence_quote=""),), {}, "근거 문장 원문에 없음"),
        ((replace(DAY, ends_at="2027-08-30"),), {}, "근거 문장에 날짜 없음"),
        ((replace(DAY, starts_at="2027-08-31", ends_at="2027-08-09"),), {}, "날짜 순서 오류"),
        ((replace(DAY, evidence_quote=ARMY.evidence_quote),), {}, "근거 문장에 날짜 없음"),
    ],
)
def test_an_unclear_notice_is_left_alone_and_says_why(days, more, why) -> None:
    assert _why(_notice(*days, **more)) == why


RESERVE_RULE = When(notice="복학 일정", deadline="예비군.*신고")
BUSINESS_RULE = When(notice="휴학 일정", deadline="창업휴학")
SPAN = "2027.08.09.(월) ~ 2027.08.31.(화)"


@pytest.mark.parametrize(
    ("rule", "head", "tail", "is_ours"),
    [
        (RULE, "일반휴학 (일반휴학연기) | 인터넷 신청 | ", " | 2027.09.01.(수) 개강", True),
        (RULE, "일반 휴학: ", "", True),
        (RULE, "군입휴학 | 인터넷 신청 | ", " | 입영일 15일 전부터", False),
        (RULE, "군입휴학연기 | 인터넷 신청 | ", " | 일반 휴학 중 군입영자", False),
        (RULE, "학교 방문 | ", " ※ 입영일자 경과 시: 일반휴학 후 군입휴학연기 신청 요망", False),
        (RULE, "일반휴학 후 군입휴학연기 신청: ", "", False),
        (RULE, "구분 | 일반휴학 | 군입휴학 | 기간 | ", "", False),
        (RULE, "일반휴학 신청 취소: ", "", False),
        (RULE, "일반휴학 | 2027.08.02. ~ 2027.08.06. | 군입휴학 | ", "", False),
        (RULE, "신청 기간: ", "", False),
        (BUSINESS_RULE, "창업휴학 | 학교 방문 | ", " | 위원회 심의 필요", True),
        (BUSINESS_RULE, "일반휴학 | 인터넷 신청 | ", " | 창업휴학은 따로", False),
        (BACK_RULE, "1. 복학신청기간: ", "", True),
        (BACK_RULE, "2027학년도 2학기 복학 신청: ", "", True),
        (BACK_RULE, "월반복학 신청 | ", "", False),
        (BACK_RULE, "군제대복학신청 | ", "", False),
        (BACK_RULE, "예비군 편성 신고 기간: ", " 복학 신청 뒤", False),
        (BACK_RULE, "(2) 기간: ", "", False),
        (RESERVE_RULE, "예비군 편성 신고 기간: ", "", True),
        (RESERVE_RULE, "1. 복학신청기간: ", " 예비군 편성 신고는 따로", False),
        (RESERVE_RULE, "예비군 훈련 기간: ", "", False),
        (RESERVE_RULE, "(2) 기간: ", "", False),
    ],
)
def test_the_day_of_another_line_is_not_taken_by_a_right_name(rule, head, tail, is_ours) -> None:
    """AI가 이름은 맞게 적고 표의 다른 줄에서 날과 근거를 가져올 수 있다."""
    quote = f"{head}{SPAN}{tail}"
    label = "예비군 편성 신고" if rule is RESERVE_RULE else f"{rule.deadline} 신청"
    day = due(label, "2027-08-31", "2027-08-09", quote=quote)
    title = BACK_TITLE if rule.notice == BACK_RULE.notice else TITLE
    notice = _notice(day, title=title, body_text=f"안내\n{quote}")
    found = next_date(rule, SPRING, [notice], date(2027, 7, 1), lambda n: n.body_text)
    if is_ours:
        assert isinstance(found, NextDate) and found.ends_on == date(2027, 8, 31)
    else:
        assert isinstance(found, Unsure)
        assert found.why in {"근거 문장이 다른 절차", "근거 문장의 기간 불분명"}


def test_an_end_without_its_month_is_still_the_same_period() -> None:
    for quote in ("일반휴학: 2027. 8. 9.(월) ~ 31.(화)", "일반휴학 8월 9일~31일 | 9월 1일 개강"):
        assert isinstance(
            _find(_notice(replace(DAY, evidence_quote=quote), body_text=quote)), NextDate
        )


def test_the_year_and_the_term_must_be_the_same_as_written() -> None:
    old = QUOTE.replace("2027", "2026")
    wrong = _notice(replace(DAY, evidence_quote=old), body_text=BODY.replace("2027", "2026"))
    assert _why(wrong) == "근거 문장의 연도 불일치"
    far = "일반휴학 2027.11.02. ~ 2027.11.20."
    day = replace(DAY, starts_at="2027-11-02", ends_at="2027-11-20", evidence_quote=far)
    assert _why(_notice(day, body_text=far)) == "해당 학기 밖 날짜"


def test_two_notices_or_half_read_ones_are_left_alone() -> None:
    again = replace(_notice(), id="again", posted_at="2027-06-30")
    assert _why(_notice(), again) == "같은 학기 공고 둘 이상"
    assert _why(_notice(), whole=False) == "공고 분석 미완료"


def test_a_notice_that_never_came_is_told_once_it_is_late() -> None:
    """제목이 달라져 못 알아보면 답이 조용히 빈 채로 남는다."""
    renamed = _notice(title="2027학년도 2학기 휴학 신청 안내")
    late = _find(renamed, today=date(2027, 7, 1))
    assert late == Unsure("", "2027학년도 2학기 휴학 일정", "2027-07-01", "공고 없음")
    assert _find(renamed, today=date(2027, 6, 30)) is None
    assert _find(_notice(), today=date(2027, 10, 20)) is None  # 왔다가 지난 것은 빠진 것이 아니다
    assert isinstance(_find(_notice(), today=date(2028, 1, 1)), Unsure)  # 그다음 학기가 안 왔다


@pytest.mark.parametrize("other", ["월반복학 신청", "유급복학 신청", "복학 신청(대학원)"])
def test_a_day_for_other_people_is_never_taken(other: str) -> None:
    """`월반복학 신청`에도 `복학 신청`이 들어 있다. 하나만 남았다고 그것을 쓰지 않는다."""
    lines = ["복학 신청 2027.08.02. ~ 2027.08.31.", "월반복학 2027.08.02. ~ 2027.08.13."]
    usual = due("일반복학 인터넷 신청", "2027-08-31", "2027-08-02", quote=lines[0])
    theirs = due(other, "2027-08-13", "2027-08-02", quote=lines[1])
    notice = _notice(usual, theirs, title=BACK_TITLE, body_text="\n".join(lines))
    found = next_date(BACK_RULE, SPRING, [notice], date(2027, 7, 1), lambda n: n.body_text)
    assert isinstance(found, Unsure) and found.why == "해당 마감 없음"

    plain = replace(usual, label="2027학년도 2학기 복학 신청")
    clear = replace(notice, deadlines=(plain, theirs))
    found = next_date(BACK_RULE, SPRING, [clear], date(2027, 7, 1), lambda n: n.body_text)
    assert isinstance(found, NextDate) and found.ends_on == date(2027, 8, 31)


@pytest.mark.parametrize(
    ("rule", "title", "labels"),
    [
        (BACK_RULE, BACK_TITLE, ("일반복학 신청", "복학 신청(학교 방문)")),
        (BACK_RULE, BACK_TITLE, ("일반복학 인터넷 신청", "복학 신청(학교 방문)")),
        (RULE, TITLE, ("인터넷 일반휴학 신청", "일반휴학연기 신청")),
    ],
)
def test_two_days_of_one_procedure_are_two_even_if_one_is_named_oddly(rule, title, labels) -> None:
    quotes = ("신청 2027.08.09. ~ 2027.08.31.", "신청 2027.08.09. ~ 2027.08.20.")
    ends = ("2027-08-31", "2027-08-20")
    days = [due(x, e, "2027-08-09", quote=q) for x, e, q in zip(labels, ends, quotes, strict=True)]
    notice = _notice(*days, title=title, body_text="\n".join(quotes))
    found = next_date(rule, SPRING, [notice], date(2027, 7, 1), lambda n: n.body_text)
    assert isinstance(found, Unsure) and found.why == "해당 마감 둘 이상"


def test_a_notice_for_graduate_students_is_not_ours() -> None:
    theirs = _notice(title="2027학년도 2학기 대학원 휴학 일정 및 절차 안내")
    assert _find(theirs, today=date(2027, 6, 30)) is None


def test_a_wrong_year_is_told_not_forgotten() -> None:
    day = replace(DAY, starts_at="2026-08-09", ends_at="2026-08-31")
    assert _why(_notice(day)) == "근거 문장에 날짜 없음"


@pytest.mark.parametrize(
    "title",
    [
        "2027학년도 2학기 일반휴학 신청기간 연장 안내",
        "2027-2학기 휴학 일정 변경 안내",
        "휴학 일정 변경 안내(신청기간 연장)",
    ],
)
def test_a_later_change_empties_the_line(title: str) -> None:
    changed = read_notice("changed", title, posted="2027-08-20")
    why = _why(_notice(), changed, today=date(2027, 8, 21))
    assert _find(_notice(), changed, today=date(2027, 9, 1)) is None  # 기간이 지나면 잊는다
    assert why in {"이후 변경 공고 있음", "같은 학기 공고 둘 이상"}


def test_a_change_of_something_else_leaves_the_line() -> None:
    others = [
        read_notice("a", "2027학년도 2학기 수강신청 일정 변경 안내", posted="2027-08-20"),
        read_notice("b", "2027학년도 1학기 휴학 일정 변경 안내", posted="2027-08-20"),
        read_notice("c", "2027학년도 2학기 휴학 신청기간 연장 안내", posted="2027-06-01"),
    ]
    assert isinstance(_find(_notice(), *others), NextDate)


@pytest.mark.parametrize(
    "more",
    [
        " 예정",
        " - 기간은 예비군연대 사정에 따라 변경될 수 있음",
        " 사정에 따라 변동 될 수 있음",
        "\n※ 위 기간은 변경될 수 있음",
    ],
)
def test_a_day_that_may_change_is_not_fixed(more: str) -> None:
    text = f"휴학 안내\n{QUOTE}{more}\n등록금 납부 예정"
    assert _why(_notice(DAY, body_text=text)) == "미확정 일정"
    assert isinstance(_find(_notice(DAY, body_text=text.replace(more, ""))), NextDate)


def test_an_unclear_day_is_forgotten_once_it_is_over() -> None:
    maybe = _notice(DAY, body_text=f"{QUOTE} 예정")
    assert _why(maybe, today=date(2027, 8, 31)) == "미확정 일정"
    assert _find(maybe, today=date(2027, 9, 1)) is None


def test_the_newest_term_wins() -> None:
    title = TITLE.replace("2027학년도 2학기", "2028학년도 1학기")
    quote = "일반휴학 2028.02.10. ~ 2028.02.29."
    day = due("일반휴학 신청", "2028-02-29", "2028-02-10", quote=quote)
    later = _notice(day, title=title, posted="2027-12-14", body_text=quote)
    found = _find(_notice(), replace(later, id="next"), today=date(2027, 12, 20))
    assert isinstance(found, NextDate) and (found.term, found.notice_id) == (Term(2028, 1), "next")


# ── 빠짐과 채움은 한 자리에서 ─────────────────────────────────────────────

REFILL = Refill(RULE, SPRING, "{term} 신청은 {dots}입니다.")
LINES = (
    PassingLine("2027-02-26", "2027학년도 1학기 신청은 2027.2.10.~2.26.입니다.", REFILL),
    PassingLine("2027-02-26", "https://old", REFILL, is_link=True),
    PassingLine("2027-02-26", "겨울에는 쉽니다."),
)


def test_a_line_is_kept_then_dropped_or_filled_never_both() -> None:
    found = _find(_notice())
    kept = lines_on(LINES, date(2027, 2, 26), lambda _: found)
    assert (kept.texts, kept.links, kept.filled) == ({}, {}, ())  # 아직 맞는 글은 두고 기다린다
    dropped = lines_on(LINES, date(2027, 2, 27))
    assert set(dropped.texts.values()) == {""} and dropped.links == {"https://old": ""}
    filled = lines_on(LINES, date(2027, 7, 1), lambda _: found)
    assert filled.texts == {
        LINES[0].text: "2027학년도 2학기 신청은 2027.8.9.~8.31.입니다.",
        LINES[2].text: "",
    }
    assert filled.links == {"https://old": "https://www.kw.ac.kr/fall"}
    assert filled.filled == (found,)
    unsure = lines_on(LINES, date(2027, 7, 1), lambda _: _find(_notice(ARMY)))
    assert set(unsure.texts.values()) == {""} and len(unsure.unsure) == 1


def test_what_we_refill_is_the_same_words_as_the_answer_we_checked() -> None:
    """지금의 날을 넣은 글이 답에 그대로 있는지는 `test_passing_lines`가 본다."""
    refilled = {k for k, lines in passing_lines().items() for x in lines if x.refill}
    assert refilled == {
        "military-reserve-on-leave",
        "military-reserve-training-hours",
        "status-leave-late-application",
        "status-leave-limit",
        "status-reserve-forces-leave",
        "status-return-after-military",
        "status-startup-leave",
        "tuition-leave-payment-timing",
    }


# ── 학생이 보는 답 ───────────────────────────────────────────────────────

BACK = "2027학년도 2학기 복학 일정 및 절차 안내 공고"
BACK_QUOTE = "1. 복학신청기간: 2027. 8. 2.(월) ~ 8. 31.(화)"
OLD_LINK = "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53854"
KEY = "status-return-after-military"


@pytest.fixture
def back(client: TestClient) -> Notice:
    raw = {
        "id": KEY,
        "category": "학적변동",
        "questions": ["전역하고 복학 어떻게 함?"],
        "answer": "원래 답입니다.",
        "sources": [{"title": "학칙", "url": "https://www.kw.ac.kr/ko/life/bachelor_info08.jsp"}],
        "last_verified": "2026-11-07",
    }
    files = {FAQ: json.dumps({"entries": [raw]}).encode(), LINKS: b'{"links": {}}'}
    SqliteQuestionRepository(client.app.state.container.db).replace(1, files)  # type: ignore[attr-defined]
    day = due("복학 신청", "2027-08-31", "2027-08-02", quote=BACK_QUOTE)
    return read_notice("back", BACK, day, posted="2027-06-22", body_text=f"안내\n{BACK_QUOTE}")


def _post(client: TestClient, notice: Notice, *, whole: bool = True) -> None:
    store(client, notice)
    repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
    repo.save_sync_state(NoticeSyncState(notice.id, assets_complete=whole))


def _see(client: TestClient, day: date) -> tuple[dict, str]:
    """그날의 답과 화면에 나오는 글. 모양의 글은 굵은 곳마다 잘려 있어 이어 붙인다."""
    book = client.app.state.container.questions  # type: ignore[attr-defined]
    book._now = lambda: datetime(day.year, day.month, day.day, 9, tzinfo=KST).timestamp()
    found = client.get(f"/api/v1/questions/{KEY}").json()
    shape = found["shape"]
    rich = [*shape["points"], *(s["text"] for s in shape["steps"]), *shape["warn"]]
    said = ["".join(text for text, _ in line) for line in rich]
    return found, "\n".join([*found["paragraphs"], *found["conditions"], found["how_to"], *said])


def _links(answer: dict) -> set[str]:
    return {s["url"] for s in answer["shape"]["steps"]} - {""}


def test_the_answer_moves_to_the_next_term_with_its_notice(client: TestClient, back) -> None:
    before, said = _see(client, date(2027, 2, 26))
    assert "2027년 2월 1일~26일" in said and _links(before) == {OLD_LINK}
    between, said = _see(client, date(2027, 6, 1))
    assert "2월 1일" not in said and _links(between) == set()

    _post(client, back)
    after, said = _see(client, date(2027, 6, 23))
    assert "2027학년도 2학기 복학 신청 기간은 2027년 8월 2일~31일입니다." in said
    assert "2027학년도 2학기 복학 신청은 2027년 8월 2일~31일이에요." in said
    assert _links(after) == {back.source_url} and not after["past"]
    assert after["announcement"]["notice_id"] == "back"  # 채운 날짜는 근거와 함께 보인다
    over, said = _see(client, date(2027, 9, 1))
    assert "8월 2일" not in said and _links(over) == set()


def test_a_notice_still_being_read_fills_nothing(client: TestClient, back) -> None:
    _post(client, back, whole=False)
    answer, said = _see(client, date(2027, 6, 23))
    assert "8월 2일" not in said and _links(answer) == set()
    book = client.app.state.container.questions  # type: ignore[attr-defined]
    assert [(k, one.why) for k, _, one in book.unfilled()] == [(KEY, "공고 분석 미완료")]
    repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
    failed = NoticeSyncState(back.id, assets_complete=True, last_error="ai_fell_back_to_rule")
    repo.save_sync_state(failed)  # 학교가 고친 글을 AI가 못 읽어 옛 마감이 남았다
    assert "8월 2일" not in _see(client, date(2027, 6, 24))[1]
    _post(client, replace(back, analysis_source="rule"))
    assert "8월 2일" not in _see(client, date(2027, 6, 25))[1]
