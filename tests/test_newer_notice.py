"""근거로 쓴 공고보다 나중 학기의 공고가 나온 답: 알아채기, 옛 날짜 접기, 내보내기."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.question_source import FAQ, LINKS
from app.domain.emphasis import mark
from app.domain.newer_notice import (
    Folding,
    Post,
    PostedNotices,
    Renewal,
    Term,
    folding_of,
    is_about,
    is_outdated,
    set_aside,
    term_of,
)
from app.domain.passing_lines import PassingLine
from app.domain.questions import QuestionIndex
from app.domain.told_days import ToldDay
from app.seed import asks
from app.services import question_book
from tests.fixtures import build_sample_notices

HQ = "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID={}"
DEPT = "https://electric.kw.ac.kr/community/s_notice.php?BoardMode=view&UID={}"
RULE = "https://rule.kw.ac.kr/lmxsrv/law/lawFullContent.do?SEQ=21&SEQ_HISTORY=675"
TOKEN = "owner-token-for-tests"


# ── 학기 읽기 ───────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("title", "term"),
    [
        ("2027학년도 1학기 수강신청 공고", Term(2027, 1)),
        ("공지 [학사] 2026-2 수강신청자료집", Term(2026, 3)),
        ("2026-2학기 재학생 등록금 납부 안내", Term(2026, 3)),
        ("2026학년도 ２학기 셔틀버스 운행일정 공지", Term(2026, 3)),
        ("2027년도 1학기 국가근로장학금 신청 안내", Term(2027, 1)),
        ("2026학년도 동계 계절수업 수강신청 안내", Term(2026, 4)),
        ("2026학년도 여름방학 학습코칭", Term(2026, 2)),
        ("2026학년도 4차 다전공 신청 안내", None),
        ("2026-2027 겨울방학 교육 프로그램", None),
        ("수강신청 안내", None),
    ],
)
def test_the_term_is_read_from_the_title(title: str, term: Term | None) -> None:
    assert term_of(title) == term


def test_terms_follow_the_school_year() -> None:
    year = [Term(2026, n) for n in (1, 2, 3, 4)]
    assert year == sorted(year) and year[-1] < Term(2027, 1)
    assert [t.name for t in year[2:]] == ["2026학년도 2학기", "2026학년도 동계"]


# ── 같은 공고의 나중 학기 ───────────────────────────────────────────────
def renewal(cited: list[Post], *posted: Post) -> Renewal | None:
    return PostedNotices(posted).renewal(cited)


OLD = Post("공지 [학사] 2026학년도 2학기 수강신청 공고", HQ.format(900))


def test_the_term_decides_not_the_number_or_the_day() -> None:
    new = Post("2027학년도 1학기 수강신청 공고", HQ.format(100), "100", "2026-07-01")
    older = Post("2026학년도 1학기 수강신청 공고", HQ.format(950), "950", "2026-12-30")
    found = renewal([OLD], older, new)
    assert found is not None and found.new is new and found.old is OLD
    assert (found.old_term.name, found.mixed) == ("2026학년도 2학기", False)
    assert renewal([OLD], older) is None


@pytest.mark.parametrize(
    ("cited", "posted"),
    [
        ("2026학년도 2학기 수강신청 공고", "2027학년도 1학기 외국인 유학생 수강신청 공고"),
        ("2026학년도 2학기 수강신청 공고", "[대학원] 2027학년도 1학기 수강신청 안내"),
        ("2026학년도 2학기 국가장학금 2차 신청 안내", "2027학년도 1학기 국가장학금 1차 신청 안내"),
        ("2026학년도 2학기 수강신청 공고", "2027학년도 1학기 수강신청 변경 안내"),
        ("2026학년도 2학기 신입생 합격자 발표", "2027학년도 1학기 신입생 합격자 발표"),
        ("2026학년도 하계 계절수업 안내", "2026학년도 동계 계절수업 안내"),
        ("2026학년도 여름방학 학습코칭 안내", "2026학년도 2학기 학습코칭 안내"),
        ("2026학년도 2학기 수강신청 공고", "2027학년도 수강신청 공고"),
        ("수강신청 공고", "2027학년도 1학기 수강신청 공고"),
    ],
)
def test_other_notices_are_not_the_same_one(cited: str, posted: str) -> None:
    assert renewal([Post(cited, HQ.format(1))], Post(posted, HQ.format(2), "2")) is None


def test_an_answer_that_already_uses_the_new_one_is_fine() -> None:
    new = Post("2027학년도 1학기 수강신청 공고", HQ.format(2), "2")
    assert renewal([OLD, Post(f"공지 {new.title}", new.url)], new) is None


def test_a_department_does_not_replace_the_school() -> None:
    title = "2027학년도 1학기 수강신청 공고"
    assert renewal([OLD], Post(title, DEPT.format(7), "d7")) is None
    mine = Post("2026학년도 2학기 수강신청 공고", DEPT.format(3))
    assert renewal([mine], Post(title, DEPT.format(7), "d7")) is not None


@pytest.mark.parametrize(
    ("cited", "posted"),
    [
        # 지급 안내는 학기마다 다시 볼 글이다
        (
            "2026학년도 2학기 국가장학금 지급 안내(1차)",
            "2027학년도 1학기 국가장학금 지급 안내(1차)",
        ),
        # 근거의 제목 앞에 붙은 부서 이름은 공고의 이름이 아니다
        (
            "경력개발팀 공지 2026학년도 2학기 온라인 이력서 클리닉 안내",
            "2027학년도 1학기 온라인 이력서 클리닉 안내",
        ),
    ],
)
def test_names_are_matched_past_what_the_school_adds(cited: str, posted: str) -> None:
    assert renewal([Post(cited, HQ.format(1))], Post(posted, HQ.format(2), "2")) is not None


def test_a_notice_is_about_the_words_that_are_asked() -> None:
    asked = ["강의실 에어컨 고장은 어디에 신고하나요?", "학식·편의시설"]
    assert not is_about("2027학년도 1학기 행정부서 업무시간 안내", asked)
    assert is_about("공지 2027학년도 1학기 수강신청 공고", ["폐강 기준은 몇 명인가요?", "수강신청"])


def test_the_basis_is_a_cited_notice_that_can_be_opened() -> None:
    here = Post("2026학년도 2학기 수강신청 공고", HQ.format(900), "900")
    swapped = Post(OLD.title, "https://www.kw.ac.kr/ko/life/notice.jsp?DUID=900&BoardMode=view")
    posted = PostedNotices([here])
    assert posted.basis([Post("학칙", RULE), swapped]) is here
    assert posted.basis([Post("학칙", RULE)]) is None


# ── 옛 날짜 ─────────────────────────────────────────────────────────────
SEEN = Renewal(OLD, OLD, Term(2026, 3), Term(2027, 1), mixed=False)


@pytest.mark.parametrize(
    "line",
    [
        "1학년 신청일은 8월 24일이에요.",
        "신청은 8.20~21에 해요.",
        "신청기간(9.14.~9.17.)은 끝났어요.",
        "9.23 운행",
        "1월 말까지 선발해요.",
        "18일은 공대, 19일은 자연대예요.",
        "11.17.(화) 17:00까지예요.",
        "접수는 2026.7.6.~7.10.이었어요.",
        "2026-11-02~11-06 식단표 기준이에요.",
        "2026학년도 2학기 공고 기준이에요.",
        "2026-2 기준이에요.",
        "2026-2학기에는 지급하지 않아요.",
        "신청 시간은 2026학년도 2학기 기준 10:00~15:00예요.",
        "2027학년도 1학기는 2월에 하고, 2026학년도 2학기는 8월에 했어요.",
    ],
)
def test_old_dates_are_found(line: str) -> None:
    assert is_outdated(line, SEEN)


@pytest.mark.parametrize(
    "line",
    [
        "교육지원팀 02-940-5022~3으로 전화해요.",
        "재입학금은 1,250,000원이에요.",
        "복학은 개강 후 3주 안에 허가돼요.",
        "입영일 15일 전부터 신청하고 처리에 3일 정도 걸려요.",
        "신청 시간은 10:00~15:00예요.",
        "학칙 제3조와 제20조 제1항을 따라요.",
        "평점 3.5 이상이면 3학점 더 신청할 수 있어요.",
        "평점 4.5~3.8은 92점이에요.",
        "직전 성적이 1.25 이상 1.50 미만이에요.",
        "수업일수 4분의 1(1/4)을 넘기면 안 돼요.",
        "학년도는 매년 3월 1일에 시작해요.",
        "2월·8월 말에 일정이 올라와요.",
        "2020학년도 신입생부터 달라요.",
        "2024학년도 1학기부터 공결이 아니에요.",
        "2026학년도 2학기까지 낸 등록금은 이월돼요.",
        "학칙(2026.8.12. 개정)을 따라요.",
        "2027학년도 1학기 수강신청은 2027.2.18.~2.23. 예정이에요.",
        "2027학년도 평가 기간은 4월 20일~5월 3일이에요.",
        "학정번호는 0000-1-1077-01처럼 적어요.",
    ],
)
def test_what_is_not_an_old_date_stays(line: str) -> None:
    assert not is_outdated(line, SEEN)


def test_a_bare_date_is_unclear_when_both_terms_are_cited() -> None:
    both = replace(SEEN, mixed=True)
    answer = shaped(points=[mark("신청은 2월 10일부터예요."), mark("한 번만 돼요.")])
    assert folding_of(answer, SEEN).body == {0}
    assert folding_of(answer, both) == Folding(past=True)
    explicit = shaped(points=[mark("2026학년도 2학기는 9월 7일이었어요.")])
    assert folding_of(explicit, both).body == {0}


# ── 접기 ────────────────────────────────────────────────────────────────
def said(lines: list[Any]) -> list[str]:
    return ["".join(text for text, _ in line) for line in lines]


def shaped(**more: Any) -> dict[str, Any]:
    shape = {"short": "내 분반만 돼요", "figure": None, "points": [], "steps": [], "warn": []}
    return {"shape": {**shape, "cases": [], "contacts": [], **more}}


def steps(*texts: str) -> list[dict[str, Any]]:
    return [{"text": mark(t), "klas": "", "url": ""} for t in texts]


def folded(answer: dict[str, Any], seen: Renewal = SEEN) -> tuple[Folding, dict[str, Any]]:
    folding = folding_of(answer, seen)
    return folding, set_aside(answer, seen, folding)


def test_old_lines_move_and_the_rest_stays() -> None:
    figure = {"kind": "table", "title": "2026-2 일정", "rows": [["1학년", "", "8월 20일"]]}
    answer = shaped(
        short="8월 20일이에요",
        figure=figure,
        points=[mark(x) for x in ("먼저 볼 것", "9월 7일이에요.", "나중 볼 것", "9월 8일이에요.")],
        warn=[mark("한 번만 돼요.")],
        cases=[{"if": "1학년이에요", "then": mark("내 분반만 돼요.")}],
    )
    folding, found = folded(answer)
    shape, outdated = found["shape"], found["outdated"]
    assert folding.clean and not folding.past
    assert (shape["short"], shape["figure"], outdated["figure"]) == ("", None, figure)
    assert said(shape["points"]) == ["먼저 볼 것", "나중 볼 것"]
    assert len(shape["warn"]) == len(shape["cases"]) == 1
    assert (outdated["term"], outdated["at"]) == ("2026학년도 2학기", 1)
    assert said(outdated["lines"]) == ["8월 20일이에요", "9월 7일이에요.", "9월 8일이에요."]
    assert len(answer["shape"]["points"]) == 4 and answer["shape"]["figure"] is figure


def test_rules_leave_the_answer_as_it_is() -> None:
    folding, found = folded(shaped(points=[mark("하나"), mark("둘")]))
    assert folding == Folding()
    assert found["outdated"] == {"term": "2026학년도 2학기", "at": 2, "figure": None, "lines": []}


def test_a_line_that_points_back_goes_with_the_one_before() -> None:
    points = ["9월 7일~8일에 바꿔요.", "이 기간이 아니면 바꿀 수 없어요.", "여석이 있어야 해요."]
    folding, found = folded(shaped(points=[mark(x) for x in points]))
    assert folding.clean and said(found["shape"]["points"]) == ["여석이 있어야 해요."]


@pytest.mark.parametrize(
    "more",
    [
        # 단서만 접으면 옛 값이 지금 것으로 보인다
        {"short": "8:20~10:30에만 다녀요", "points": [mark("2026학년도 2학기 공지 기준이에요.")]},
        {"points": [mark("7월 7일에 모집했어요."), mark("위 서류는 2026학년도 2학기 기준이에요.")]},
        # 경우와 주의에는 아직 맞는 규정이 섞여 있다
        {"cases": [{"if": "입영이 늦어요", "then": mark("3월 29일을 지나면 연기를 신청해요.")}]},
        {"points": [mark("9월 7일이에요.")], "warn": [mark("11월 27일은 넘길 수 없어요.")]},
        # 접은 줄을 가리키는 말이 다른 자리에 남는다
        {"points": [mark("9월 7일이에요.")], "warn": [mark("이 기간에는 취소할 수 없어요.")]},
        {
            "short": "12월 22일에 나왔어요",
            "points": [mark("그대로"), mark("이 기간에 이의신청해요.")],
        },
        # 날짜는 없지만 새 공고에서 달라질 수 있다
        {"short": "지금은 방학이라 쉬어요"},
        {"cases": [{"if": "셔틀도 타요?", "then": mark("평일 8:20~10:30에 타요.")}]},
    ],
)
def test_what_cannot_be_folded_safely_is_marked_as_a_whole(more: dict[str, Any]) -> None:
    answer = shaped(**more)
    folding, found = folded(answer)
    assert folding == Folding(past=True)
    assert found["shape"] == answer["shape"]
    assert found["outdated"] == {"term": "2026학년도 2학기", "at": 0, "figure": None, "lines": []}


def test_days_still_to_come_are_not_marked_as_the_last_term() -> None:
    """수강신청 공고로 다시 쓴 답에 자료집이 새로 나왔다. 2월은 아직 오지 않았다."""
    both = replace(SEEN, mixed=True)
    late = {"if": "늦게 복학했어요", "then": mark("2월 23일 뒤에는 24일에 신청해요.")}
    plan = mark("자료집은 2027년 1월 초에 올라올 예정이에요.")
    answer = shaped(short="2027학년도 1학기는 2월 18일이에요", points=[plan], cases=[late])
    folding, found = folded(answer, both)
    assert folding == Folding(body=frozenset({0}), steps=0)
    assert found["shape"]["cases"] == [late] and found["outdated"]["at"] == 0
    old = {"if": "지난 학기는요", "then": mark("2026학년도 2학기는 8월 20일이었어요.")}
    answer["shape"]["cases"].append(old)
    assert folding_of(answer, both) == Folding(past=True)
    unnamed = shaped(short="2월 18일이에요", points=[plan], cases=[late])
    assert folding_of(unnamed, both) == Folding(past=True)


def test_a_figure_with_days_of_the_new_term_is_not_folded() -> None:
    rows = [["2026학년도 2학기", "", "8월 18일~28일"], ["2027학년도 1학기", "", "2월 15일~26일"]]
    figure = {"kind": "table", "title": "납부 기간", "rows": rows}
    folding, found = folded(shaped(figure=figure, points=[mark("9월 7일이에요.")]))
    assert folding == Folding(past=True) and found["shape"]["figure"] is figure


def test_a_hint_stays_in_its_place_when_dates_are_folded() -> None:
    points = [mark("9월 7일이에요."), mark("2026학년도 2학기 공고 기준이에요.")]
    folding, found = folded(shaped(points=points))
    assert folding.clean and folding.past
    assert said(found["shape"]["points"]) == ["2026학년도 2학기 공고 기준이에요."]


def test_a_rule_about_the_last_term_is_not_a_date() -> None:
    case = {"if": "2026년 2학기에 냈어요", "then": mark("2026학년도 2학기까지 냈다면 이월돼요.")}
    folding, found = folded(shaped(points=[mark("2월 10일이에요.")], cases=[case]))
    assert folding.clean and found["shape"]["cases"] == [case]


def test_a_plan_for_the_new_term_is_folded_once_the_notice_is_out() -> None:
    points = ["자료집은 2027년 1월 초에 올라올 예정이에요.", "2027학년도 1학기부터 달라졌어요."]
    folding, found = folded(shaped(points=[mark(x) for x in points]))
    assert folding.clean and said(found["shape"]["points"]) == points[1:]


def test_a_side_source_does_not_change_the_screen() -> None:
    said_term = [
        {"if": "장학금을 노려요", "then": mark("12학점이에요. 2026학년도 2학기 기준이에요.")}
    ]
    assert folding_of(shaped(cases=said_term), SEEN) == Folding(shown=False)


def test_steps_are_never_left_with_a_hole() -> None:
    _, last = folded(shaped(steps=steps("신청해요.", "2026-2는 9월 7일이었어요.")))
    assert said([s["text"] for s in last["shape"]["steps"]]) == ["신청해요."]
    assert said(last["outdated"]["lines"]) == ["2026-2는 9월 7일이었어요."]
    middle, _ = folded(shaped(steps=steps("서류를 써요.", "9월 7일에 내요.", "기다려요.")))
    assert middle == Folding(past=True)


def test_an_answer_without_a_shape_is_folded_too() -> None:
    texts = {
        "conclusion": "8월 20일입니다.",
        "paragraphs": ["그대로입니다.", "9월 7일입니다."],
        "conditions": ["여석이 있어야 합니다."],
        "how_to": "KLAS에서 신청합니다.",
    }
    rich = {
        "conclusion": mark(texts["conclusion"]),
        "paragraphs": [mark(x) for x in texts["paragraphs"]],
        "conditions": [mark(x) for x in texts["conditions"]],
        "how_to": [mark(texts["how_to"])],
        "differs": [],
    }
    answer = {"shape": None, **texts, "rich": rich}
    _, found = folded(answer)
    assert found["conclusion"] == "" and found["rich"]["conclusion"] == []
    assert found["paragraphs"] == said(found["rich"]["paragraphs"]) == ["그대로입니다."]
    assert found["outdated"]["at"] == 1
    assert said(found["outdated"]["lines"]) == ["8월 20일입니다.", "9월 7일입니다."]
    late = {**answer, "how_to": "9월 7일에 엽니다."}
    assert folding_of(late, SEEN) == Folding(past=True)


# ── 화면에 주는 것 ──────────────────────────────────────────────────────
def entry(key: str, category: str, asked: str, sources: list[tuple[str, str]], **more: object):
    return {
        "id": key,
        "category": category,
        "questions": [asked],
        "answer": "정해진 날에 합니다.\n2026학년도 2학기는 9월 7일입니다.\n여석이 있어야 합니다.",
        "sources": [{"title": title, "url": url} for title, url in sources],
        "confidence": "high",
        "last_verified": "2026-11-07",
        **more,
    }


ENTRIES = [
    entry(
        "fix",
        "수강신청",
        "수강정정은 언제 하나요?",
        [(OLD.title, OLD.url)],
        valid_until="2026-09-08",
    ),
    entry(
        "pick", "수강신청", "수강신청은 언제 하나요?", [("학칙", RULE)], valid_until="2026-09-08"
    ),
    entry("again", "수강신청", "수강신청 학점은 몇 학점인가요?", [("학칙", RULE)]),
    entry(
        "hint",
        "수강신청",
        "수강신청 시간은 몇 시인가요?",
        [(OLD.title, OLD.url)],
        answer="10:00~15:00입니다.\n2026학년도 2학기 공고 기준입니다.",
        valid_until="2026-09-08",
    ),
    entry(
        "side",
        "학적변동",
        "휴학 처리는 어디서 보나요?",
        [("휴학 안내", HQ.format(30)), (OLD.title, OLD.url)],
    ),
    entry("leave", "학적변동", "휴학은 어디서 하나요?", [("휴학 안내", HQ.format(30))]),
    entry("safe", "상담·학생지원", "폭력예방교육은 꼭 들어야 하나요?", [("학칙", RULE)]),
]
POSTED = {
    "10": "2027학년도 1학기 수강신청 공고",
    "20": "2026 폭력예방교육 수강 안내 (모든 재학생 필수 이수 항목)",
    "30": "2027학년도 1학기 휴학 일정 및 절차 안내 공고",
    "40": "2027학년도 1학기 수강신청자료집",
}


@pytest.fixture
def settings() -> dict[str, str]:
    return {"ADMIN_TOKEN": TOKEN}


@pytest.fixture
def app(app):
    links = {"links": {"수강신청": [{"q": "수강"}], "학적변동": [{"q": "휴학"}]}}
    files = {
        FAQ: json.dumps({"entries": ENTRIES}).encode(),
        LINKS: json.dumps(links).encode(),
    }
    SqliteQuestionRepository(app.state.container.db).replace(1, files)
    return app


@pytest.fixture
def post(client: TestClient) -> Callable[..., None]:
    sample = replace(build_sample_notices()[0], is_sample=False, source_board="kw-notice")

    def add(*keys: str) -> None:
        client.app.state.container.notice_repo.upsert_many(
            [
                replace(sample, id=k, title=POSTED[k], source_url=HQ.format(k), department="본부")
                for k in keys
            ]
        )

    return add


def rows(client: TestClient) -> dict[str, bool]:
    groups = client.get("/api/v1/questions").json()["groups"]
    return {q["id"]: q["past"] for g in groups for s in g["sections"] for q in s["items"]}


def test_a_new_notice_opens_the_answer_again(client: TestClient, post: Callable[..., None]) -> None:
    before = client.get("/api/v1/questions/fix").json()
    assert before["past"] and before["announcement"] is None and before["outdated"] is None
    assert len(before["paragraphs"]) == 2 and before["ask"] == ""
    assert rows(client)["fix"] is True
    book = client.app.state.container.questions
    # 때가 지난 답도 고른 목록과 바로가기에서 사라지지 않는다
    assert [(q["id"], q["past"]) for q in book.rows(["fix"])] == [("fix", True)]
    assert "fix" in {q["id"] for q in book.shortcuts("수강정정")}

    post("10")
    found = client.get("/api/v1/questions/fix").json()
    assert found["announcement"]["kind"] == "newer" and found["announcement"]["notice_id"] == "10"
    assert found["announcement"]["title"] == POSTED["10"] and not found["past"]
    assert found["paragraphs"] == ["여석이 있어야 합니다."] and found["outdated"]["at"] == 0
    assert said(found["outdated"]["lines"]) == ["2026학년도 2학기는 9월 7일입니다."]
    past = {key for key, value in rows(client).items() if value}
    assert past == {"pick", "hint"}
    listed = [(q["id"], q["past"]) for q in book.rows(["fix", "pick"])]
    assert listed == [("fix", False), ("pick", True)]
    searched = client.get("/api/v1/questions", params={"q": "수강정정"}).json()["items"]
    assert {q["id"]: q["past"] for q in searched}["fix"] is False


def test_an_answer_that_cannot_be_folded_keeps_the_mark_but_not_hidden(
    client: TestClient, post: Callable[..., None]
) -> None:
    book = client.app.state.container.questions
    assert [q["past"] for q in book.rows(["hint"])] == [True]
    post("10")
    found = client.get("/api/v1/questions/hint").json()
    assert found["past"] and found["announcement"]["kind"] == "newer"
    assert found["outdated"]["at"] == 0 and found["outdated"]["lines"] == []
    assert found["paragraphs"] == ["2026학년도 2학기 공고 기준입니다."]
    listed = [(q["id"], q["past"]) for q in book.rows(["hint", "pick"])]
    assert listed == [("hint", True), ("pick", True)]
    # 때가 지났고 새 공고도 없는 답은 뒤에 둔다
    assert [q["id"] for q in book.rows(["pick", "again"])] == ["again", "pick"]


def test_the_order_does_not_change_when_a_new_notice_comes(
    client: TestClient, post: Callable[..., None]
) -> None:
    def order() -> list[str]:
        return [key for key in rows(client) if key in {"fix", "pick", "hint", "again"}]

    def by_category() -> list[str]:
        (group,) = client.app.state.container.questions.by_category(["수강신청"])
        return [q["id"] for q in group["items"]]

    assert order() == by_category() == ["again", "fix", "pick", "hint"]
    post("10")
    assert rows(client)["hint"] is True  # 지난 학기가 붙어도 자리는 그대로다
    assert order() == by_category() == ["fix", "again", "hint", "pick"]


def test_the_mark_comes_back_when_the_days_are_over(
    client: TestClient, post: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    folding = Folding(body=frozenset({0}))
    monkeypatch.setattr(question_book, "folding_of", lambda *_: folding)
    post("10")
    assert client.get("/api/v1/questions/hint").json()["past"] is True


def test_a_notice_that_does_not_touch_the_question_is_not_shown(
    client: TestClient, post: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(question_book, "folding_of", lambda *_: Folding())
    post("10")
    assert client.get("/api/v1/questions/fix").json()["announcement"]["kind"] == "newer"
    assert client.get("/api/v1/questions/side").json()["announcement"] is None


def test_a_side_notice_is_only_for_the_owner(
    client: TestClient, post: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(question_book, "folding_of", lambda *_: Folding(shown=False))
    post("10", "30")
    found = client.get("/api/v1/questions/side").json()
    assert (found["announcement"]["kind"], found["outdated"]) == ("basis", None)
    review = client.get("/api/v1/admin/answers", headers={"X-Admin-Token": TOKEN}).json()
    assert "side" in {item["id"] for item in review["items"]}


def test_notices_are_compared_only_when_they_change(
    client: TestClient, post: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    post("10")
    made = []
    real = question_book.PostedNotices
    monkeypatch.setattr(question_book, "PostedNotices", lambda x: made.append(1) or real(x))
    for _ in range(3):
        client.get("/api/v1/questions/fix")
        client.get("/api/v1/questions", params={"q": "수강"})
    assert len(made) == 1
    post("30")
    client.get("/api/v1/questions/fix")
    assert len(made) == 2


def test_a_cited_notice_is_shown_as_the_basis(
    client: TestClient, post: Callable[..., None]
) -> None:
    post("30")
    found = client.get("/api/v1/questions/leave").json()
    assert (found["announcement"]["kind"], found["announcement"]["notice_id"]) == ("basis", "30")
    assert found["outdated"] is None and len(found["paragraphs"]) == 2


def test_related_notices_are_about_the_question(client: TestClient) -> None:
    suits = client.app.state.container.questions.suits
    assert suits("fix", POSTED["10"]) and suits("fix", POSTED["40"])
    assert not suits("fix", POSTED["20"])
    assert suits("fix", "사회복지연계전공과목 수강신청 안내")  # 분류 이름이 통째로 있다
    assert not suits("fix", "폭력예방교육 신규 강좌 수강신청 이벤트")
    assert suits("leave", POSTED["30"])  # 이어진 말이 분류의 토막이 아니면 그대로 믿는다


def test_a_day_in_an_answer_is_watched_even_after_a_new_notice(
    client: TestClient, post: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """새 공고가 나왔어도 옛 학기의 말이 없는 답은 글에 적힌 때를 따로 본다."""
    book = client.app.state.container.questions
    told = ToldDay("신청은 2027년 1월 8일까지입니다.", date(2027, 1, 8), False)
    monkeypatch.setattr(question_book, "told_days", lambda _: [told])
    monkeypatch.setattr(question_book, "folding_of", lambda *_: Folding())
    post("10")
    assert "side" in {r["id"] for r in book.to_review()} and book.left_behind() == []
    assert "side" in {key for key, _, _ in book.told(date(2027, 2, 1))}
    monkeypatch.setattr(question_book, "folding_of", lambda *_: Folding(past=True))
    post("30")
    assert ("side", "10") in {(k, new.id) for k, _, new in book.left_behind()}
    assert "side" not in {key for key, _, _ in book.told(date(2027, 2, 1))}


def test_a_line_that_leaves_by_itself_is_not_a_mistake(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """빠지기 전에는 다가오는 날로 보이고, 빠진 뒤에는 틀린 말로 세지 않는다."""
    book = client.app.state.container.questions
    line = "신청은 2027년 1월 8일까지입니다."
    kept = "접수는 2027년 2월 26일까지입니다."
    timed = (PassingLine("2027-01-08", line),)
    index = book.index()
    asked = replace(index.by_id["again"], answer=f"12학점입니다.\n{line}\n{kept}")
    monkeypatch.setattr(book, "_book", lambda: (QuestionIndex([asked]), {}))
    monkeypatch.setattr(question_book, "passing_lines", lambda: {"again": timed})

    def told(day: date) -> list[str]:
        return [found.text for _, _, found in book.told(day)]

    assert told(date(2027, 1, 8)) == [line]
    assert told(date(2027, 1, 9)) == [kept]
    monkeypatch.setattr(question_book, "passing_lines", dict)
    assert told(date(2027, 1, 9)) == [line]  # 빠지지 않는 줄은 그대로 틀린 말이다


def test_suits_and_notice_links_share_one_rule(client: TestClient) -> None:
    book = client.app.state.container.questions
    rule = book.notice_rule("fix")
    assert rule.queries() == book.notice_links("fix")
    assert rule.matches(POSTED["10"]) and not rule.matches(POSTED["20"])
    assert not book.suits("fix", POSTED["20"])


def test_the_same_situation_comes_first(client: TestClient) -> None:
    detail = client.app.state.container.questions.detail
    plain = [q["id"] for q in detail("again")["related"]]
    assert "safe" not in plain
    near = [q["id"] for q in detail("again", near=["again", "safe", "gone", "pick"])["related"]]
    assert near[0] == "safe" and "again" not in near and len(near) <= 3
    assert len(set(near)) == len(near)


def test_a_marked_answer_with_a_new_notice_is_still_related(
    client: TestClient, post: Callable[..., None]
) -> None:
    detail = client.app.state.container.questions.detail
    assert detail("leave", near=["hint"])["related"][0]["id"] != "hint"
    post("10")
    first = detail("leave", near=["hint"])["related"][0]
    assert (first["id"], first["past"]) == ("hint", True)


def test_the_words_to_ask_go_out_only_for_the_same_answer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = client.app.state.container.questions.index().by_id["again"].fingerprint
    texts = {"again": {"of": now, "text": "몇 학점인가요?"}, "leave": {"of": "옛", "text": "휴학"}}
    monkeypatch.setattr(asks, "_asks", lambda: texts)
    assert client.get("/api/v1/questions/again").json()["ask"] == "몇 학점인가요?"
    assert client.get("/api/v1/questions/leave").json()["ask"] == ""


def test_the_words_to_ask_do_not_name_the_last_term(
    client: TestClient, post: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = client.app.state.container.questions.index().by_id["fix"].fingerprint
    texts = {"fix": {"of": now, "text": "2026학년도 2학기 수강정정을 묻습니다."}}
    monkeypatch.setattr(asks, "_asks", lambda: texts)
    assert client.get("/api/v1/questions/fix").json()["ask"]
    post("10")
    assert client.get("/api/v1/questions/fix").json()["ask"] == ""


def test_the_owner_sees_answers_to_check_again(
    client: TestClient, post: Callable[..., None]
) -> None:
    url, token = "/api/v1/admin/answers", {"X-Admin-Token": TOKEN}
    assert client.get(url).status_code == 401
    assert client.get(url, headers=token).json() == {"items": []}
    post("10")
    items = client.get(url, headers=token).json()["items"]
    assert [x["id"] for x in items] == ["fix", "hint", "side"]
    item = items[0]
    assert item["category"] == "수강신청"
    assert item["old"] == {"title": OLD.title, "url": OLD.url}
    assert (item["newer"]["notice_id"], item["newer"]["url"]) == ("10", HQ.format(10))
