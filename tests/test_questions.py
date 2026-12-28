"""질문과 답 자료: 서명 확인, 읽기, 찾기, 화면에 줄 모양."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from app.adapters.db.connection import SqliteManager
from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.db.repositories import SqliteCampusInfoRepository
from app.adapters.question_source import FAQ, LINKS, BadRelease, SignedQuestionSource
from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.campus import AcademicEvent
from app.domain.questions import (
    QuestionIndex,
    parse_questions,
    scholarship_names,
    split_answer,
    without_repeats,
)
from app.seed.checked_answers import (
    checked_answers,
    polite_title,
    polite_titles,
    with_added,
    with_checked,
)
from app.services import question_book
from app.services.question_book import QuestionBook

KEY = Ed25519PrivateKey.generate()
PUBLIC = base64.b64encode(KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
NOW = datetime(2026, 12, 26, 12, tzinfo=ZoneInfo("Asia/Seoul")).timestamp()
RULE = "https://rule.kw.ac.kr/lmxsrv/law/lawFullContent.do?SEQ=21&SEQ_HISTORY=675"


def entry(key: str, category: str, *questions: str, **more: object) -> dict[str, object]:
    return {
        "id": key,
        "category": category,
        "questions": list(questions),
        "answer": "첫 문장입니다. 개정일은 2026.8.12. 입니다.\n- 나머지입니다.",
        "conditions_exceptions": ["예외가 있습니다."],
        "how_to": "KLAS에서 신청합니다.",
        "contact_office": {"name": "교육지원팀", "phone": "02-940-5022~3"},
        "sources": [{"title": "학칙", "regulation": "학칙", "article": "제1조", "url": RULE}],
        "confidence": "high",
        "disagreement": None,
        "last_verified": "2026-11-07",
        **more,
    }


ENTRIES = [
    entry("leave-where", "학적변동", "휴학 신청 어디서 함?", "휴학신청 방법", "휴학 어떻게 해"),
    entry("leave-max", "학적변동", "휴학 최대 몇 학기까지 됨?", "휴학 몇 번"),
    entry("retake-limit", "재수강·성적", "재수강 몇 번까지 됨?", "재수강 횟수"),
    entry("retake-cap", "재수강·성적", "재수강하면 성적 몇까지 받음?", "재수강 상한"),
    entry(
        "scholar-national", "장학", "국장 신청 언제임?", "국가장학금 신청기간", "국가장학금 언제"
    ),
    entry("thesis", "졸업", "졸업논문 대신 다른 걸로 대체 돼?", "공모전으로 졸논 대체"),
    entry("old", "장학", "국장 2유형 언제 들어와?", "국가장학금 2유형", valid_until="2026-11-02"),
    entry("new-kind", "처음 보는 분류", "주차 등록 돼?", "차 가져가도 됨?"),
]


def payload(entries: list[dict[str, object]] = ENTRIES) -> dict[str, object]:
    return {"version": {}, "entries": entries}


def server(files: dict[str, bytes], version: int = 2, **change: object) -> httpx.Client:
    listed = {
        n: {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for n, b in files.items()
    }
    manifest: dict[str, object] = {"data_version": version, "app": "1.2", "files": listed}
    text = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    signature = base64.b64encode(KEY.sign(b"kw-mcp-data:" + text.encode())).decode()
    sent = {**manifest, "signature": signature, **change}

    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.removeprefix("/dist/data/")
        if name == "data.json":
            return httpx.Response(200, content=json.dumps(sent).encode())
        return httpx.Response(200, content=files[name])

    return httpx.Client(transport=httpx.MockTransport(answer))


def good_files(entries: list[dict[str, object]] = ENTRIES) -> dict[str, bytes]:
    links = {"links": {"장학": [{"category": "장학"}], "학적변동": [{"q": "휴학"}]}}
    return {FAQ: json.dumps(payload(entries)).encode(), LINKS: json.dumps(links).encode()}


@pytest.fixture
def make_book(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., QuestionBook]:
    monkeypatch.setattr(question_book, "MIN_QUESTIONS", 5)
    db = SqliteManager(tmp_path / "q.db")
    campus = SqliteCampusInfoRepository(db)
    campus.replace_calendar(
        2027, [AcademicEvent("2027-02-10", "2027-02-26", "2027학년도 1학기 휴학신청")]
    )

    def build(client: httpx.Client, clock: Callable[[], float] = lambda: NOW) -> QuestionBook:
        source = SignedQuestionSource("https://kw.test", client=client, public_key=PUBLIC)
        return QuestionBook(SqliteQuestionRepository(db), campus, source, now=clock)

    return build


def test_signed_release_is_taken_once(make_book: Callable[..., QuestionBook]) -> None:
    book = make_book(server(good_files()))
    assert book.step() is True
    assert book.step() is False
    assert make_book(server(good_files())).step() is False  # 다시 켜도 같은 판은 받지 않는다


def test_changed_list_or_file_is_refused(make_book: Callable[..., QuestionBook]) -> None:
    assert make_book(server(good_files(), data_version=9)).step() is False
    files = good_files()
    client = server(files)
    files[FAQ] = files[FAQ].replace(b"leave-max", b"leave-min")  # 서명한 뒤에 바뀐 파일
    with pytest.raises(BadRelease):
        SignedQuestionSource("https://kw.test", client=client, public_key=PUBLIC).fetch(0)


def test_broken_release_keeps_the_old_answers(make_book: Callable[..., QuestionBook]) -> None:
    assert make_book(server(good_files())).step()
    book = make_book(server(good_files(ENTRIES[:1]), version=3))
    assert book.step() is False
    assert book.detail("retake-limit") is not None

    down = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    book = make_book(down)
    assert book.step() is False
    assert book.detail("retake-limit") is not None


def test_failed_download_waits_an_hour(make_book: Callable[..., QuestionBook]) -> None:
    calls: list[str] = []
    clock = [NOW]

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(503)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    book = make_book(client, lambda: clock[0])
    for _ in range(10):
        book.step()
        clock[0] += 30
    assert len(calls) == 1
    clock[0] += 3600
    book.step()
    assert len(calls) == 2


def test_entries_without_a_source_or_answer_are_dropped() -> None:
    bad = [entry("a", "장학", "질문?", sources=[]), entry("b", "장학", "질문?", answer=" "), "글자"]
    assert parse_questions(payload(bad)) == []
    script = [{"title": "x", "url": "javascript:alert(1)"}]
    assert parse_questions(payload([entry("c", "장학", "질문?", sources=script)])) == []


def test_answer_splits_into_a_conclusion_and_lines() -> None:
    assert split_answer(str(ENTRIES[0]["answer"])) == (
        "첫 문장입니다.",
        ["개정일은 2026.8.12. 입니다.", "- 나머지입니다."],
    )


def test_students_shorthand_and_spacing_find_the_question() -> None:
    index = QuestionIndex(parse_questions(payload()))
    assert index.search("재수강 몇번")[0].question.id == "retake-limit"
    assert index.search("국가장학금 언제")[0].question.id == "scholar-national"
    assert index.search("아이폰 배터리") == []
    assert index.search("") == []


def test_shortcuts_need_the_word_in_the_question(make_book: Callable[..., QuestionBook]) -> None:
    book = make_book(server(good_files()))
    book.step()
    assert [q["id"] for q in book.shortcuts("휴학 신청")][0] == "leave-where"
    assert book.shortcuts("공모전") == []  # 묻는 말 하나에 스친 말
    assert all(q["id"] != "old" for q in book.shortcuts("국가장학금"))  # 지난 날짜의 답


def test_overview_keeps_every_question_and_follows_the_calendar(
    make_book: Callable[..., QuestionBook],
) -> None:
    book = make_book(server(good_files()))
    book.step()
    view = book.overview()
    ids = [q["id"] for g in view["groups"] for s in g["sections"] for q in s["items"]]
    added = ["library-loan-limit", "library-overdue-fee", "library-renew-reserve", "library-return"]
    assert sorted(ids) == sorted([*(str(e["id"]) for e in ENTRIES), *added])
    assert view["groups"][-1]["sections"][-1]["name"] == "처음 보는 분류"
    assert [(q["id"], q["event"]) for q in view["now"]] == [
        ("leave-where", {"title": "휴학 신청", "start": "2027-02-10", "end": "2027-02-26"})
    ]


def test_the_reshaped_answer_is_dropped_when_the_answer_changes_or_is_unsure(
    make_book: Callable[..., QuestionBook], monkeypatch: pytest.MonkeyPatch
) -> None:
    """옮긴 모양은 그때 본 답의 것이다. 답이 바뀌거나 자료가 서로 다르면 원래 글을 보인다."""
    book = make_book(server(good_files()))
    book.step()
    questions = book._book()[0].by_id
    now = {i: q.fingerprint for i, q in questions.items()}
    parts = {k: [] for k in ("points", "steps", "warn", "cases", "contacts")}
    shape = {"short": "짧은 답", "figure": None, **parts}
    monkeypatch.setattr(question_book, "shape_of", lambda i, f: shape if f == now[i] else None)
    sure = next(i for i, q in questions.items() if q.sure)
    assert book.detail(sure)["shape"]["short"] == "짧은 답"
    assert QuestionBook._shape(replace(questions[sure], sure=False)) is None
    now[sure] = "예전 답"
    assert book.detail(sure)["shape"] is None


def test_detail_tells_when_the_rule_was_revised_or_the_date_passed(
    make_book: Callable[..., QuestionBook],
) -> None:
    book = make_book(server(good_files()))
    book.step()
    assert book.cited_rules() == {21}
    found = book.detail("old")
    assert found is not None
    assert (found["past"], found["revised"]) == (True, False)
    assert found["office"] == {"name": "교육지원팀", "phone": "02-940-5022~3", "tel": "029405022"}
    book._repo.save_edition(21, 680, "2026-12-26")
    assert book.detail("old")["revised"] is True
    assert book.detail("없는 것") is None


def test_same_day_is_not_past() -> None:
    q = parse_questions(payload([entry("a", "장학", "질문?", valid_until="2026-12-28")]))[0]
    assert (q.past(date(2026, 12, 28)), q.past(date(2026, 12, 29))) == (False, True)


def test_question_pages_answer_even_before_the_first_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {"DATA_DIR": str(tmp_path), "TESTING": "1", "SYNC_ENABLED": "false"}.items():
        monkeypatch.setenv(name, value)
    client = TestClient(create_app(AppConfig.from_env()))
    assert client.get("/api/v1/questions").json() == {"now": [], "groups": []}
    assert client.get("/api/v1/questions", params={"q": "휴학"}).json()["items"] == []
    assert client.get("/api/v1/questions/none").status_code == 404
    assert client.get("/api/v1/answers", params={"q": "휴학"}).json()["questions"] == []


def test_only_questions_about_the_topic_are_found() -> None:
    index = QuestionIndex(parse_questions({"entries": ENTRIES}))
    found = [h.question.id for h in index.search("휴학 언제까지")]
    assert found and all(i.startswith("leave") for i in found)
    assert index.search("아이폰") == []


def asked(
    key: str, category: str, *questions: str, answer: str = "그렇습니다."
) -> dict[str, object]:
    return entry(key, category, *questions, answer=answer, conditions_exceptions=[], how_to="")


STUDENT_WORDS = QuestionIndex(
    parse_questions(
        payload(
            [
                asked(
                    "credit-max",
                    "수강신청",
                    "수강신청은 최대 몇 학점까지 되나요?",
                    answer="19학점까지, 평점 3.5 이상이면 22학점까지입니다.",
                ),
                asked("culture-22", "졸업", "22학번은 교양을 몇 학점 들어야 하나요?"),
                asked("return-when", "학적변동", "복학 신청은 언제 하나요?", "복학 신청 기간"),
                asked("leave-where", "학적변동", "휴학 신청은 어디서 하나요?", "휴학 신청 방법"),
                asked("leave-missed", "학적변동", "휴학 신청 기간을 놓쳤는데 어떻게 하나요?"),
                asked("leave-max", "학적변동", "휴학은 최대 몇 학기까지 할 수 있나요?"),
                asked("held-back", "학적변동", "유급을 신청할 수 있나요?"),
                asked("quit", "학적변동", "자퇴는 어떻게 하나요?", "자퇴 신청 방법"),
                asked("transfer", "전과·전공배정", "전과 자격은 어떻게 되나요?", "전과 조건"),
                asked("extend", "졸업", "졸업유예 신청 조건은 무엇인가요?", "졸업 연기 돼?"),
                asked("password", "IT·계정", "KLAS 비밀번호를 잊어버렸는데 어떻게 하나요?"),
                asked("grade-wrong", "재수강·성적", "성적 이의신청은 언제 하나요?", "성적 정정"),
                asked("grade-when", "재수강·성적", "성적은 언제 나오나요?"),
                asked("office", "기타", "학과 사무실 전화번호는 어디서 찾나요?"),
                asked("dorm-phone", "기숙사", "기숙사 전화번호는 어떻게 되나요?"),
                asked("dorm-heat", "기숙사", "기숙사에서 전기장판을 쓸 수 있나요?"),
                asked("sharing", "장학", "나눔장학금은 어떻게 신청하나요?"),
                asked("meal", "학식·편의시설", "함지마루는 몇 시까지 하나요?"),
            ]
        )
    )
)


def ids(query: str) -> list[str]:
    return [h.question.id for h in STUDENT_WORDS.search(query, 100)]


def test_a_sentence_finds_only_what_it_asks_about() -> None:
    found = ids("복학하는데 이번 학기에 22학점 신청할 수 있나요?")
    assert "credit-max" in found[:2]
    assert "held-back" not in found and len(found) <= 3  # `신청할 수 있나요`만 같다
    assert ids("휴학 신청 기간 놓쳤는데 지금이라도 할 수 있나요")[0] == "leave-missed"
    assert ids("휴학신청어디서할수있어요")[0] == "leave-where"
    assert ids("2027학년도 1학기 휴학 신청")[0] == "leave-where"


def test_a_single_word_keeps_everything_about_it() -> None:
    assert {"leave-where", "leave-missed", "leave-max"} <= set(ids("휴학"))
    assert ids("함지마루") == ["meal"]  # `함`으로 시작해도 묻는 말이 아니다


def test_numbers_are_read_with_their_unit() -> None:
    assert ids("22학점") == ["credit-max"]
    assert ids("22학번")[0] == "culture-22"
    assert "credit-max" not in ids("22학번")
    assert ids("3.5") == ["credit-max"]
    assert ids("5") == []  # `3.5`의 `5`가 아니다


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("학교 그만둘 때 뭐 해야 해", "quit"),
        ("학교 그만뒀으면 하는데", "quit"),
        ("졸업 미뤄도 되나요", "extend"),
        ("졸업을 미룰 수 있어?", "extend"),
        ("클라스 비번 까먹었는데", "password"),
        ("성적이 잘못 나온 것 같아요", "grade-wrong"),
        ("점수가 이상해요", "grade-wrong"),
        ("소융에서 전정으로 옮기려면", "transfer"),
        ("소융 다니는데 정융으로 가고 싶어요", "transfer"),
        ("화공에서 신소재로 옮기려면", "transfer"),  # 표에 없는 학과라도 옮긴다는 말이면 된다
        ("과 옮기는 조건", "transfer"),
        ("과사 번호 알려줘", "office"),
        ("긱사 번호 알려줘", "dorm-phone"),
        ("나눔장학금 신청", "sharing"),
    ],
)
def test_students_verbs_and_nicknames_mean_the_schools_words(query: str, found: str) -> None:
    assert ids(query)[0] == found


def test_what_the_data_does_not_have_brings_few_questions() -> None:
    for query in ("수영장은 언제 열려요", "드론 자격증 따는 법 알려주세요", "오늘 날씨 어때"):
        assert len(ids(query)) <= 3, query


OBJECTS = QuestionIndex(
    parse_questions(
        payload(
            [
                asked("money-result", "장학", "국가장학금 결과는 어디서 확인하나요?", "국장 결과"),
                asked("money-when", "장학", "국가장학금 신청은 언제인가요?", "국장 신청 기간"),
                asked("thesis-fail", "졸업", "졸업논문에서 떨어지면 등록금을 또 내야 하나요?"),
                asked("dorm-pick", "기숙사", "기숙사 선발 기준은 무엇인가요?", "기숙사 누가 뽑힘?"),
                asked("dorm-price", "기숙사", "기숙사비는 얼마인가요?"),
                asked("closed", "수강신청", "신청한 과목이 폐강되면 어떻게 하나요?", "폐강 과목"),
                asked("closed-size", "수강신청", "폐강 기준은 몇 명인가요?", "과목 폐강 인원"),
                asked("over", "수강신청", "최대 학점을 넘겨 신청하면 어떻게 되나요?", "학점 초과"),
                asked("degree", "다전공", "복수전공을 하면 학위를 2개 받나요?", "다전공 학위"),
                asked("double-credit", "다전공", "복수전공은 몇 학점인가요?", "다전공 학점"),
                asked("office", "기타", "학과 사무실 전화번호는 어디서 찾나요?", "과사 전화번호"),
                asked(
                    "office-math", "기타", "수학과 사무실 전화번호는 어떻게 되나요?", "수학과 과사"
                ),
                asked(
                    "passport",
                    "증명서·학생증",
                    "영문 이름은 학교에 어떻게 등록하나요?",
                    answer="여권 영문명과 다르면 학적 정보를 고쳐야 합니다.",
                ),
            ]
        )
    )
)


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("국장 떨어졌는지 어디서 봐요", "money-result"),  # 논문에서 떨어진 답이 앞서지 않는다
        ("졸논 떨어졌는데 어떡해요", "thesis-fail"),
        ("기숙사 떨어졌는데 왜죠", "dorm-pick"),
        ("듣던 과목이 없어졌어요", "closed"),
        ("19학점 넘게 신청하면 어떻게 돼요", "over"),
        ("복전하면 졸업장 두 개 나와?", "degree"),
        ("과사 번호 어떻게 알아요", "office"),  # 묻지 않은 학과의 답보다 앞이다
        ("수학과 과사 번호 알려줘", "office-math"),
        ("여권 영문명이랑 다르게 나와요", "passport"),  # 답에만 적힌 말이라도 절반이 넘으면 보인다
    ],
)
def test_a_verb_is_read_with_its_object(query: str, found: str) -> None:
    assert OBJECTS.search(query, 100)[0].question.id == found


def test_a_question_typed_as_it_is_comes_first_and_neighbours_are_asked_apart() -> None:
    title = "휴학은 최대 몇 학기까지 할 수 있나요?"
    assert ids(title)[0] == "leave-max"
    alike = {h.question.id for h in STUDENT_WORDS.alike(title)}
    assert {"leave-where", "leave-missed"} <= alike


def test_a_lead_in_is_not_the_conclusion() -> None:
    conclusion, rest = split_answer("국가장학금 신청기간은 다음과 같습니다.\n- 1학기: 11월")
    assert (conclusion, rest) == ("국가장학금 신청기간", ["- 1학기: 11월"])


def test_repeated_conditions_are_dropped_but_new_numbers_stay() -> None:
    answer = "재수강은 C+ 이하 과목만 가능합니다. 같은 과목은 2회까지입니다."
    repeated, new = "재수강은 C+ 이하 과목만 가능합니다", "같은 과목은 3회까지입니다."
    assert without_repeats([repeated, new], answer) == [new]


def test_scholarship_names_are_spelled_out() -> None:
    assert scholarship_names("국장 신청 언제임?") == ["국가장학금"]
    assert scholarship_names("장학금 신청 어디다 해?") == ["장학금"]


def test_search_puts_the_dated_question_first(make_book: Callable[..., QuestionBook]) -> None:
    book = make_book(server(good_files()))
    book.step()
    first = book.search("휴학 언제까지")[0]
    assert first["id"] == "leave-where" and first["event"]["end"] == "2027-02-26"
    assert book.notice_links("scholar-national") == [{"q": "국가장학금"}]


def test_the_date_stays_even_when_the_sentence_trims_its_question(
    make_book: Callable[..., QuestionBook], monkeypatch: pytest.MonkeyPatch
) -> None:
    book = make_book(server(good_files()))
    book.step()
    book.overview()
    monkeypatch.setattr(QuestionIndex, "search", lambda *_: [])
    assert book.search("휴학 언제까지")[0]["event"]["end"] == "2027-02-26"
    assert book.search("휴학하면 장학금 날아가나요") == []


@pytest.mark.parametrize("links", [b"[]", b"not json", b'{"links": null}', b'{"links": {"a": 1}}'])
def test_a_broken_links_file_does_not_replace_the_good_one(
    make_book: Callable[..., QuestionBook], links: bytes
) -> None:
    book = make_book(server(good_files()))
    book.step()
    book._source._client = server({**good_files(), LINKS: links}, version=3)
    book._next_check = 0.0
    assert book.step() is False
    assert book.notice_links("leave-where") == [{"q": "휴학"}]
    assert book.shortcuts("휴학 신청")


def test_private_contacts_and_odd_links_are_not_kept(
    make_book: Callable[..., QuestionBook],
) -> None:
    source = {"title": "a", "url": "https://user:p@evil.example/x"}
    odd = entry("odd", "기타", "이상한 주소?", sources=[source, {"title": "b", "url": RULE}])
    leak = entry("leak", "기타", "누구한테 물어봄?", how_to="010-1234-5678로 연락")
    late = entry("late", "기타", "언제까지였음?", valid_until="2026.11.02")
    book = make_book(server(good_files([*ENTRIES, odd, leak, late])))
    book.step()
    found = {k: book.detail(k) for k in ("odd", "leak", "late")}
    assert [s["url"] for s in found["odd"]["sources"]] == [RULE]
    assert "1234-5678" not in found["leak"]["how_to"]
    assert found["late"]["past"] is True


_NOT_AN_ANSWER = re.compile(
    r"나와 있지 않|자료에(?:는)? 없|문서에(?:는)? 없|확인되지 않|확정할 수 없|명시되어 있지"
    r"|알 수 없|다를 수 있|오래된 (?:안내|글|자료)|20(?:0\d|1\d)년 (?:FAQ|안내|자료|기준)"
    r"|추정|것으로 보입"
)


def test_checked_answers_are_answers() -> None:
    """옛 자료라 모른다는 말을 학생에게 하지 않는다. 근거도 있어야 한다."""
    for key, mine in checked_answers().items():
        if mine.get("hidden"):
            assert set(mine) == {"hidden", "checked_on"}, key
            continue
        told = [mine["conclusion"], *mine["paragraphs"], *mine["conditions"]]
        told += [mine["how_to"], mine["differs"]]
        assert mine["conclusion"] and len(mine["conclusion"]) <= 120, key
        assert re.fullmatch(r"(?:20\d\d-\d\d-\d\d)?", mine["valid_until"]), (
            key
        )  # 빈 글자도 정한 것이다
        assert not _NOT_AN_ANSWER.search(" ".join(told)), key
        assert mine["sources"] and all(s["url"].startswith("http") for s in mine["sources"]), key
        assert not re.search(r"01[016789]-?\d{3,4}-?\d{4}", json.dumps(mine)), key
        assert split_answer(mine["conclusion"])[1] == [], key  # 결론은 한 문장이다


def test_a_checked_answer_covers_the_old_one_until_a_newer_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.seed import checked_answers as seed

    mine = {
        "conclusion": "지금은 이렇습니다.",
        "paragraphs": ["2026.8.12.부터입니다. 두 번째 문장입니다."],
        "conditions": [],
        "how_to": "",
        "differs": "",
        "sources": [{"title": "공지", "url": "https://www.kw.ac.kr/x", "date": ""}],
        "checked_on": "2026-12-27",
        "valid_until": "2027-03-01",
    }
    answers = {"leave-where": mine, "gone": {"hidden": True, "checked_on": "2026-12-27"}}
    monkeypatch.setattr(seed, "checked_answers", lambda: answers)
    old = parse_questions(
        {"entries": [entry(k, "학적변동", "질문?") for k in ("leave-where", "gone", "other")]}
    )
    first, other = with_checked(old)
    assert split_answer(first.answer)[0] == "지금은 이렇습니다."
    assert (first.title, first.office_name) == ("질문?", "교육지원팀")
    assert first.valid_until == "2027-03-01" and other.answer.startswith("첫 문장입니다.")
    newer = entry("leave-where", "학적변동", "질문?", last_verified="2027-01-10")
    assert with_checked(parse_questions({"entries": [newer]}))[0].answer.startswith("첫 문장")


def test_questions_are_asked_politely() -> None:
    titles = polite_titles()
    assert len(titles) >= 370 and len(set(titles.values())) == len(titles)
    for key, title in titles.items():
        assert re.search(r"(?:요|까)\?$", title) and len(title) <= 34, (key, title)
    assert polite_title("new", "졸업앨범 언제 찍음?") == "졸업앨범 언제 찍음?"  # 모르는 말은 그대로
    for blunt, polite in (
        ("졸업사진 언제 함?", "졸업사진 언제 하나요?"),
        ("이거 돼?", "이거 되나요?"),
        ("장학금 있음?", "장학금 있나요?"),
        ("얼마임?", "얼마인가요?"),
    ):
        assert polite_title("new", blunt) == polite


def test_the_old_wording_still_finds_the_question() -> None:
    key = next(iter(polite_titles()))
    (q,) = with_checked(parse_questions({"entries": [entry(key, "학적변동", "복학 언제 함?")]}))
    assert q.title == polite_titles()[key] and "복학 언제 함?" in q.phrasings


def test_our_own_questions_join_the_book_but_are_not_counted_as_received(
    make_book: Callable[..., QuestionBook],
) -> None:
    """도서 대출처럼 KW Campus에 없는 질문은 seed에서 더한다. 받은 자료가 없으면 이것도 없다."""
    book = make_book(server(good_files()))
    assert book.search("도서 대출") == []
    book.step()
    first = book.search("도서 대출 권수")[0]
    assert first["id"] == "library-loan-limit"
    assert "20권" in book.detail("library-loan-limit")["shape"]["short"]


_SEED_CATEGORIES = {
    "scholar": "장학",
    "tuition": "등록·등록금",
    "enroll": "수강신청",
    "grade": "재수강·성적",
    "class": "수업·출석",
    "season": "계절학기",
    "status": "학적변동",
    "military": "병무·예비군",
    "grad": "졸업",
    "multi": "다전공",
    "transfer": "전과·전공배정",
    "exchange": "학점교류·교환학생",
    "career": "진로·취업",
    "dorm": "기숙사",
    "campus": "학식·편의시설",
    "shuttle": "셔틀·교통",
    "library": "도서관",
    "club": "동아리·학생자치",
    "cert": "증명서·학생증",
    "it": "IT·계정",
    "support": "상담·학생지원",
    "etc": "기타",
}


def _seed_question_index() -> QuestionIndex:
    checked = checked_answers()
    shapes_path = Path(__file__).resolve().parents[1] / "app" / "seed" / "answer_shapes.json"
    shapes = json.loads(shapes_path.read_text(encoding="utf-8"))
    entries = []
    for qid, title in polite_titles().items():
        mine = checked.get(qid)
        if mine and (mine.get("hidden") or "questions" in mine):
            continue
        shape = shapes.get(qid) or {}
        answer = (
            "\n".join(
                [shape.get("short", ""), *(shape.get("points") or ()), *(shape.get("warn") or ())]
            ).strip()
            or title
        )
        conditions = [
            f"{c.get('if', '')} {c.get('then', '')}".strip() for c in (shape.get("cases") or ())
        ]
        how_to = " ".join(s.get("text", "") for s in (shape.get("steps") or ()))
        category = (mine or {}).get("category") or _SEED_CATEGORIES.get(qid.split("-")[0], "기타")
        entries.append(
            entry(
                qid,
                category,
                title,
                answer=answer,
                conditions_exceptions=conditions,
                how_to=how_to,
                last_verified="2026-11-01",
            )
        )
    return QuestionIndex(with_added(with_checked(parse_questions({"entries": entries}))))


def test_student_queries_find_expected_answers_and_trim_low_relevance() -> None:
    fixture = Path(__file__).parent / "fixtures" / "student_queries.json"
    cases = json.loads(fixture.read_text(encoding="utf-8"))
    required = {
        "국장",
        "재수강",
        "B0 재수강",
        "장학금 언제 들어와",
        "졸업요건",
        "휴학 연장",
        "휴학 어떻게 신청해",
        "등록금 분납",
        "알바",
        "학고",
        "돈 주는 거",
        "토익",
        "과 바꾸기",
        "군대",
        "썸머",
        "윈터",
        "재수강 방법",
        "학사경고 조건",
        "계절학기 비용",
        "성적 발표",
        "드랍 기준",
        "수꾸",
        "국장 소득분위",
        "막학기 최소학점",
        "셔틀버스 시간표",
        "전과 방법",
        "성적 언제 나와",
    }
    assert len(cases) >= 78
    assert required <= {c["query"] for c in cases}
    annotated = [c for c in cases if "notices" in c and "situations" in c]
    assert len(annotated) >= 30

    index = _seed_question_index()
    answered_hits = 0
    answered_total = 0
    empty_noise: list[tuple[str, list[str]]] = []
    for case in cases:
        query = case["query"]
        expected = case["expected"]
        for qid in expected:
            assert qid in index.by_id, qid
        found = [h.question.id for h in index.search(query, 100)]
        if expected:
            answered_total += 1
            if any(qid in found[:3] for qid in expected):
                answered_hits += 1
        elif found:
            empty_noise.append((query, found[:3]))

    assert not empty_noise, empty_noise
    # seed 색인은 제목만 있고 다른 물음(phrasings)이 없어 전체 자료에서 통과하는 두 건을 허용한다
    assert answered_hits >= answered_total - 2, (answered_hits, answered_total)
    for tight in ("졸업요건", "등록금 분납", "휴학 연장"):
        assert len(index.search(tight, 100)) <= 15, tight


def test_aspect_words_do_not_cut_out_true_topic_answers() -> None:
    index = _seed_question_index()
    for query, expected in (
        ("썸머", "season-max-credits"),
        ("윈터", "season-max-credits"),
        ("썸머 수강료", "season-fee"),
        ("윈터 학점", "season-max-credits"),
        ("재수강 방법", "enroll-retake"),
        ("학사경고 조건", "grade-academic-warning-dismissal"),
        ("계절학기 비용", "season-fee"),
        ("성적 발표", "grade-transcript-issue"),
        ("드랍 기준", "grade-course-drop"),
        ("수꾸", "enroll-wishlist"),
        ("국장 소득분위", "scholar-national-type1-income"),
        ("막학기 최소학점", "enroll-final-semester-min"),
        ("셔틀버스 시간표", "shuttle-route-schedule"),
        ("전과 방법", "transfer-procedure-timing"),
        ("성적 언제 나와", "grade-transcript-issue"),
    ):
        found = [h.question.id for h in index.search(query, 20)]
        assert expected in found[:3], (query, found[:5])


PHRASING_GUARD = QuestionIndex(
    parse_questions(
        payload(
            [
                asked(
                    "grade-required-course-retake",
                    "재수강·성적",
                    "전공필수에서 F를 받으면 꼭 재수강해야 하나요?",
                    "전필 F 받으면 무조건 재수강?",
                    "교필 과목명 바뀌었는데 뭐 들어야 함?",
                    "필수과목 폐지되면 안 들어도 됨?",
                    answer="동일과목으로 지정된 필수과목이면 이름이 바뀐 과목을 들어야 합니다.",
                ),
                asked(
                    "tuition-leave-payment-timing",
                    "등록·등록금",
                    "휴학을 신청하면 등록금을 안 내도 되나요?",
                    "휴학 신청하면 등록금 안 내도 됨?",
                    answer="휴학을 신청한 뒤에는 등록금을 낼 수 없으니 내지 않아도 됩니다.",
                ),
                asked(
                    "status-leave-tuition-library",
                    "학적변동",
                    "휴학 중에도 등록금을 내야 하나요?",
                    "휴학 중에 등록금 내야 됨?",
                    answer="휴학 중에는 등록금을 내지 않고 복학할 때 그 학기 등록금을 냅니다.",
                ),
                asked(
                    "tuition-military-leave-carryover",
                    "등록·등록금",
                    "군휴학하면 이미 낸 등록금은 어떻게 되나요?",
                    "군휴학하면 낸 등록금 어케 됨?",
                    "군휴학 언제부터 신청 가능?",
                    answer="낸 등록금은 이월되지 않고 휴학한 날에 따라 돌려받습니다.",
                ),
                asked(
                    "status-leave-how-to-apply",
                    "학적변동",
                    "휴학 신청은 어디서 하나요?",
                    "휴학 신청 방법 알려줘",
                    "휴학 신청하면 등록금 내야 됨?",
                    answer=(
                        "일반휴학은 KLAS에서 신청하며 휴학을 신청한 뒤에는 등록금을 낼 수 없습니다."
                    ),
                ),
                asked(
                    "grad-major-credits",
                    "졸업",
                    "졸업하려면 전공을 몇 학점 들어야 하나요?",
                    "전공 몇 학점 들어야 졸업함?",
                    "부전공 몇 학점, 복전 몇 학점?",
                    answer="다전공 학점은 복수전공 45학점, 부전공 21학점입니다.",
                ),
                asked(
                    "multi-major-credit-reduction",
                    "다전공",
                    "다전공을 하면 주전공 학점이 줄어드나요?",
                    "복전이나 부전공 하면 본전공 학점 줄어?",
                    answer="복수전공이나 부전공을 이수하면 주전공 최소 이수학점이 달라집니다.",
                ),
                asked(
                    "multi-double-credits",
                    "다전공",
                    "복수전공은 몇 학점인가요?",
                    "복전 몇 학점 채워야 돼?",
                    answer="복수전공은 보통 45학점 이상 이수해야 합니다.",
                ),
                asked(
                    "multi-chambit-college",
                    "다전공",
                    "참빛인재대학 복수전공은 몇 학점인가요?",
                    "참빛인재대 복전 부전공 학점",
                    answer="참빛인재대학 복수전공과 부전공 이수학점 기준입니다.",
                ),
                asked(
                    "multi-cancel",
                    "다전공",
                    "복수전공 포기는 어떻게 하나요?",
                    "복전 취소하면 들은 학점 어떻게 됨?",
                    answer=(
                        "복수전공을 포기하면 이미 취득한 학점은 일반선택이나 부전공으로 인정됩니다."
                    ),
                ),
                asked(
                    "multi-incomplete-graduation",
                    "다전공",
                    "다전공을 이수하지 못하면 졸업을 못 하나요?",
                    "졸업 때까지 부전공 학점 못 채우면?",
                    "복전 학점 못 채우면 어떻게 돼?",
                    answer=(
                        "다전공 이수학점을 채우지 못하면 포기 신청을 하거나 "
                        "추가 학기를 등록해야 졸업합니다."
                    ),
                ),
            ]
        )
    )
)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("교필 과목명 바뀌었는데 뭐 들어야 함?", "grade-required-course-retake"),
        ("휴학 신청하면 등록금 내야 됨?", "status-leave-how-to-apply"),
        ("부전공 몇 학점, 복전 몇 학점?", "grad-major-credits"),
        ("복전 학점 못 채우면 어떻게 돼?", "multi-incomplete-graduation"),
    ],
)
def test_shorthand_phrasings_stay_in_the_top_three(query: str, expected: str) -> None:
    found = [h.question.id for h in PHRASING_GUARD.search(query, 20)]
    assert expected in found[:3], (query, found[:5])


def test_nearest_question_gives_one_similar_fallback_when_search_is_empty(
    make_book: Callable[..., QuestionBook],
) -> None:
    book = make_book(server(good_files()))
    book.step()
    assert book.search("휴학 택배 주소 어떻게 써") == []
    near = book.nearest("휴학 택배 주소 어떻게 써")
    assert len(near) == 1 and near[0]["id"].startswith("leave-")
    assert book.nearest("아이폰 배터리") == []


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("posco", []),  # `sc`와 `co`가 인스타그램 주소에 들어 있다
        ("instagram", ["club"]),
        ("rotc", []),
        ("26-1 장학금", ["money"]),
        ("2027 장학금", ["money"]),
        ("2027년에 장학금", ["money"]),
        ("K-MOOC", ["mooc"]),
        ("C#", []),  # 성적 `C`가 아니다
        ("C 재수강", ["grade"]),
    ],
)
def test_english_words_match_whole_and_years_are_not_the_topic(
    query: str, found: list[str]
) -> None:
    club = entry("club", "동아리·학생자치", "학생회 계정은 어디서 찾나요?")
    club["answer"] = "scope.example/instagram 과 protocol 문서에 있습니다."
    rows = [
        club,
        entry("money", "장학", "장학금은 언제 신청하나요?"),
        entry("grade", "재수강·성적", "C 받은 과목을 재수강할 수 있나요?"),
        entry("mooc", "수업·출석", "K-MOOC 문의는 어디로 하나요?"),
        entry("cross", "학점교류·교환학생", "2026 겨울 학점교류 신청은 언제인가요?"),
    ]
    index = QuestionIndex(parse_questions({"entries": rows}))
    assert [h.question.id for h in index.search(query)] == found
