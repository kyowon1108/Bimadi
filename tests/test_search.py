from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.adapters.question_source import FAQ, LINKS
from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.eligibility import Condition, Duty, EligibilityCriteria, Role
from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from app.domain.school_rules import ENROLL, GUIDE, LAW, LAW_RESULT, OFFICE, RuleText
from app.domain.search import (
    Lexicon,
    Normalizer,
    SearchKit,
    Suggester,
    Suggestion,
    SuggestKind,
    build_search,
)
from app.domain.series import PastNotice, series_key
from app.seed.checked_answers import checked_answers, polite_titles
from tests.support.notices import store_one

pytestmark = pytest.mark.today("2026-12-28")

TITLES = {
    "national": "2027학년도 1학기 국가장학금 1차 신청 안내",
    "fair": "[한국장학재단] 2026 대전 일자리 박람회",
    "grades": "2027학년도 1학기 성적우수 및 프론티어장학금 신청 안내",
    "double": "2027학년도 1학기 다전공 신청 안내",
    "winter": "2026학년도 동계 계절수업 수강신청 안내",
    "graduate": "2026학년도 전기 2차 졸업사정 안내",
    "dorm": "행복기숙사 입사자 모집",
    "leave": "2027학년도 1학기 휴학 일정 안내",
    "ai": "AI 활용사례 공모전",
    "email": "학교 email 점검",
    "piano": "피아노 매각 공고(기간 연장)",
}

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


@pytest.fixture(scope="module")
def kit() -> SearchKit:
    return build_search({key: {"title": title} for key, title in TITLES.items()}, ["장학금 신청"])


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("국장", {"national"}),  # `한국장학재단`에도 `국장`이 들어 있다
        ("복전", {"double"}),
        ("계절학기", {"winter"}),
        ("졸업요건", {"graduate"}),
        ("국가 장학금", {"national"}),
        ("긱사", {"dorm"}),
        ("기숙사 합격", set()),
        ("휴학은 언제까지", {"leave"}),
        ("휴학 연장", {"leave"}),  # 드문 `연장`만 맞은 피아노 공고가 아니다
        ("기간 연장", {"piano"}),
        ("1학기 시간표", set()),  # `1학기`만 맞은 글은 찾는 것이 아니다
        ("1학기 휴학 복학 일정", {"leave"}),  # 가벼운 말도 맞으면 보탠다
        # 학기, 차수, 연도가 다른 글은 찾는 것이 아니다
        ("2학기 휴학", set()),
        ("2학기 국가장학금", set()),
        ("2차 국가장학금", set()),
        ("국가장학금 2차", set()),
        ("2026 휴학", set()),
        ("2028학년도 휴학", set()),
        ("26년 휴학", set()),
        ("27년 휴학", {"leave"}),
        ("26학년도 휴학", set()),
        ("27학년도 1학기 휴학", {"leave"}),
        ("2차 졸업사정", {"graduate"}),
        ("2차 기숙사", {"dorm"}),  # 차수가 적히지 않은 글은 남긴다
        ("2차 신청", set()),  # 때와 가벼운 말뿐이면 모두 맞아야 한다
        # 어느 글에도 없는 말이 섞였으면 찾는 글이 없는 것이다
        ("다전공 취소", set()),
        ("기숙사 발표", set()),
        ("ai", {"ai"}),
        ("없는말", set()),
        ("   ", set()),
    ],
)
def test_students_words_find_the_schools_words(kit: SearchKit, query: str, found: set[str]) -> None:
    result = kit.engine.search(query)
    assert set(result.scores) == found
    assert result.corrected == ""


@pytest.mark.parametrize(
    ("title", "query", "is_found"),
    [
        ("2027학년도 1·2학기 휴학 안내", "2학기 휴학", True),
        ("국가근로 1~3차 모집", "2차 국가근로", True),
        ("2026~2027 휴학 안내", "2026 휴학", True),
        ("휴학 안내", "2학기 휴학", True),
        ("2차전지 특강 1차 모집", "2차전지 특강", True),  # `2차전지`는 차수가 아니다
        ("2차전지 특강 1차 모집", "2차 전지 특강", True),
        ("2차 전지 특강 1차모집", "2차전지 특강", True),
        ("멘토 1차모집", "멘토 2차", False),
        ("멘토 1차추가모집", "멘토 2차", False),
        ("개교 90년 기념 휴학 안내", "2027년 휴학", True),
        ("4차 산업혁명 특강 1차 모집", "4차 산업혁명 특강", True),
        ("2027년 1차 휴학 안내", "2027년 2차 휴학", False),
    ],
)
def test_only_another_time_of_the_same_kind_is_left_out(
    title: str, query: str, is_found: bool
) -> None:
    kit = build_search({"n": {"title": title, "body": "2학기 휴학. 2학기"}})
    assert bool(kit.engine.search(query).scores) is is_found


@pytest.mark.parametrize("times", [1, 40])
@pytest.mark.parametrize("query", ["다전공 취소", "기숙사 발표", "국가장학금 결과"])
def test_other_notices_do_not_change_what_a_word_means(times: int, query: str) -> None:
    """`취소`와 `발표`가 다른 공지에 아무리 많아도, 모집하는 글은 찾는 글이 아니다."""
    more = {
        f"{t} {n}": {"title": t}
        for t in ("수강 취소", "합격 발표", "선발 결과")
        for n in range(times)
    }
    kit = build_search({key: {"title": title} for key, title in TITLES.items()} | more)
    assert kit.engine.search(query).scores == {}


def test_a_time_word_with_a_light_word_needs_both() -> None:
    """`2학기`만 맞았거나 `시간표`만 맞은 글은 `2학기 시간표`가 아니다."""
    titles = ["2학기 등록금 안내", "셔틀 시간표", "계절수업 시간표", "버스 시간표", "식당 시간표"]
    kit = build_search({t: {"title": t} for t in titles})
    assert kit.engine.search("2학기 시간표").scores == {}


@pytest.mark.parametrize(
    ("typed", "meant"),
    [
        ("장학긍", "장학금"),
        ("수강싱청", "수강신청"),
        ("wkdgkrrma", "장학금"),
        ("gbgkr", "휴학"),
        ("ㅅㄱㅅㅊ", "수강신청"),
        ("장학긍 언제", "장학금 언제"),
    ],
)
def test_misspelled_words_are_corrected(kit: SearchKit, typed: str, meant: str) -> None:
    assert kit.engine.search(typed).corrected == meant
    assert kit.engine.search(typed).scores
    assert kit.engine.search(typed, exact=True).scores == {}


def test_right_words_are_left_alone(kit: SearchKit) -> None:
    for query in ("박람회", "email", "한의학과", "토익"):
        assert kit.engine.search(query).corrected == ""


def test_passing_mentions_in_summary_and_body_come_last() -> None:
    kit = build_search(
        {
            "title": {"title": "예비군 훈련 안내"},
            "summary": {"title": "공결 안내", "summary": "예비군 훈련은 공결로 처리합니다"},
            "body": {"title": "복학 안내", "body": "예비군 신고도 하세요. 예비군 신고 필수."},
        }
    )
    found = kit.engine.search("예비군")
    assert list(found.scores) == ["title", "body", "summary"]
    assert found.title_ids == {"title"}

    # 재수강이 제목에 있는 공지가 먼저고, 스친 국가장학금 공지는 그 뒤다
    with_title = build_search(
        {
            "retake": {"title": "2027학년도 1학기 재수강 신청 안내"},
            "national": {
                "title": "2027학년도 1학기 국가장학금 1차 신청 안내",
                "topics": "국가장학금 장학금",
                "summary": "복학 전 계절학기 재수강 시 이수학점에 주의하세요",
                "body": "계절학기로 재수강하는 경우 직전학기 학점이 삭제됩니다. 재수강 주의.",
            },
        }
    )
    assert list(with_title.engine.search("재수강").scores) == ["retake", "national"]

    # 스친 글만 있으면 제목 일치가 아닌 자리로 표기된다
    from app.domain.search import Place

    retake_kit = build_search(
        {
            "national": {
                "title": "2027학년도 1학기 국가장학금 1차 신청 안내",
                "topics": "국가장학금 장학금",
                "summary": "복학 전 계절학기 재수강 시 이수학점에 주의하세요",
                "body": "계절학기로 재수강하는 경우 직전학기 학점이 삭제됩니다. 재수강 주의.",
            }
        }
    )
    fallback = retake_kit.engine.search("재수강")
    assert set(fallback.scores) == {"national"}
    assert fallback.places["national"] < Place.IN_CONDITIONS
    assert "national" not in fallback.title_ids


def test_condition_only_matches_are_marked_separately() -> None:
    kit = build_search(
        {
            "exempt": {
                "title": "법학부 졸업논문 면제서류 제출 안내",
                "topics": "졸업논문 면제서류",
                "conditions": "TOEIC 800점 이상",
            },
            "passing": {
                "title": "도서관 안내",
                "body": "토익 책 대출. 토익 강좌 안내.",
            },
        }
    )
    res = kit.engine.search("토익")
    assert list(res.scores) == ["exempt", "passing"]
    assert res.in_conditions_only is True


def test_autocomplete_follows_half_typed_and_wrongly_typed_words() -> None:
    entries = [
        Suggestion("장학금", SuggestKind.WORD, weight=30),
        Suggestion("장바구니", SuggestKind.WORD, weight=3),
        Suggestion("국가장학금", SuggestKind.WORD, weight=5),
        Suggestion("정보융합학부", SuggestKind.DEPARTMENT),
        Suggestion("휴학은 언제 신청하나요", SuggestKind.QUESTION, "q1"),
        Suggestion("장학금 신청 안내", SuggestKind.NOTICE, "n1"),
    ]
    suggester = Suggester(entries, Normalizer(), Lexicon())

    def texts(query: str, *kinds: SuggestKind) -> list[str]:
        return [s.text for s in suggester.suggest(query, kinds or tuple(SuggestKind))]

    assert texts("장하") == ["장학금", "장학금 신청 안내"]
    assert texts("ㅈㅎ")[0] == "장학금"
    assert texts("국장") == ["국가장학금"]
    assert texts("정융") == ["정보융합학부"]
    assert texts("gbgkr") == ["휴학은 언제 신청하나요"]
    assert texts("장", SuggestKind.NOTICE) == ["장학금 신청 안내"]
    assert texts(" ") == []


def test_one_kind_does_not_fill_the_whole_list() -> None:
    many = [Suggestion(f"장학 {i}", SuggestKind.WORD, weight=i) for i in range(20)]
    one = Suggestion("장학 질문", SuggestKind.QUESTION, "q")
    found = Suggester([*many, one], Normalizer(), Lexicon()).suggest("장학")
    assert len(found) == 8
    assert one in found


@pytest.mark.parametrize("typed", ["emai 점검", "2028학년도 휴학", "제40회", "aii 공모전"])
def test_short_english_and_numbers_are_never_corrected(kit: SearchKit, typed: str) -> None:
    assert kit.engine.search(typed).corrected == ""
    assert kit.reader.read(typed).corrected == ""


def test_words_used_in_questions_are_not_corrected() -> None:
    notices = {"a": {"title": "국가장학금 신청 안내"}}
    asked = build_search(notices, other_texts=["국가장학굼은 이렇게 쓴 답도 있다"])
    assert asked.reader.read("국가장학굼").corrected == ""
    assert build_search(notices).reader.read("국가장학굼").corrected == "국가장학금"


def test_an_exact_search_also_looks_for_the_letters_typed() -> None:
    kit = build_search({"a": {"title": "국장 임용"}, "b": {"title": "국가장학금"}})
    assert set(kit.engine.search("국장").scores) == {"b"}
    assert set(kit.engine.search("국장", exact=True).scores) == {"a", "b"}


def _make_catalog_notice(
    nid: str,
    title: str,
    *,
    dept: str = "학사지원팀",
    purpose: NoticePurpose = NoticePurpose.ACADEMIC,
    topics: tuple[str, ...] = (),
    summary: str = "",
    body: str = "",
    conds: tuple[Condition, ...] = (),
    duties: tuple[Duty, ...] = (),
    ends_at: str = "2027-01-20T18:00",
) -> Notice:
    return Notice(
        id=nid,
        source_board="kw-notice",
        board_label="광운대 메인 공지",
        department=dept,
        college="",
        title=title,
        summary=summary,
        body_text=body,
        source_url=f"https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID={nid}",
        posted_at="2026-12-20",
        updated_at="2026-12-20",
        purpose=purpose,
        topics=topics,
        deadlines=(DeadlineSpec(label="신청", kind=DeadlineKind.APPLY, ends_at=ends_at),),
        eligibility=EligibilityCriteria(conditions=conds, duties=duties, quoted=bool(conds)),
    )


def _catalog_notices() -> list[Notice]:
    return [
        _make_catalog_notice(
            "national",
            "2027학년도 1학기 국가장학금 1차 신청 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.MONEY,
            topics=("국가장학금", "장학금", "학자금지원구간"),
            summary="재학생은 1차에 신청하며 계절학기 재수강 시 이수학점에 주의하세요",
            body=(
                "복학 전 계절학기로 재수강하는 경우 직전학기 이수학점이 삭제됩니다. "
                "계절학기 재수강 주의."
            ),
            conds=(Condition("직전학기 12학점, 80점 이상"),),
            duties=(Duty("계절학기 재수강 시 반환"),),
        ),
        _make_catalog_notice(
            "merit",
            "2027학년도 1학기 성적우수 및 프론티어장학금 신청 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.MONEY,
            topics=("성적장학금", "장학금", "프론티어장학"),
        ),
        _make_catalog_notice(
            "work",
            "2027학년도 1학기 국가근로장학금 학생 신청 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.MONEY,
            topics=("국가근로", "근로장학", "장학금"),
        ),
        _make_catalog_notice(
            "installment",
            "2027학년도 1학기 등록금 분할납부 신청 안내",
            dept="재무팀",
            purpose=NoticePurpose.MONEY,
            topics=("등록금", "분할납부"),
        ),
        _make_catalog_notice(
            "payment",
            "2026학년도 2학기 교내장학금 지급 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.MONEY,
            topics=("장학금", "지급"),
        ),
        _make_catalog_notice(
            "loan",
            "2027학년도 1학기 학자금대출 신청 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.MONEY,
            topics=("학자금대출", "등록금", "생활비대출"),
        ),
        _make_catalog_notice(
            "housing",
            "2027학년도 주거안정장학금(월세 지원) 신청 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.MONEY,
            topics=("장학금", "주거", "월세"),
        ),
        _make_catalog_notice(
            "leave",
            "2027학년도 1학기 휴학 일정 및 절차 안내",
            topics=("휴학", "일반휴학", "창업휴학"),
        ),
        _make_catalog_notice(
            "military",
            "2027학년도 1학기 군입휴학 및 입영 안내",
            topics=("군입휴학", "군휴학", "병무", "입영"),
        ),
        _make_catalog_notice(
            "return",
            "2027학년도 1학기 복학 신청 안내",
            topics=("복학", "일반복학"),
        ),
        _make_catalog_notice(
            "double",
            "2027학년도 1학기 다전공(복수·부전공) 신청 안내",
            dept="교육지원팀",
            topics=("다전공", "복수전공", "부전공"),
        ),
        _make_catalog_notice(
            "micro",
            "2027학년도 1학기 마이크로전공 신청 안내",
            dept="교육혁신원",
            topics=("마이크로전공", "다전공"),
        ),
        _make_catalog_notice(
            "transfer",
            "2027학년도 1학기 전과 신청 안내",
            dept="교육지원팀",
            topics=("전과", "학적변동"),
        ),
        _make_catalog_notice(
            "sugang",
            "2027학년도 1학기 수강신청 및 수강정정 공고",
            dept="교육지원팀",
            topics=("수강신청", "수강정정", "수강포기", "장바구니"),
        ),
        _make_catalog_notice(
            "winter",
            "2026학년도 동계 계절수업 수강신청 안내",
            dept="교육지원팀",
            topics=("계절수업", "동계계절", "계절학기"),
        ),
        _make_catalog_notice(
            "graduate",
            "2026학년도 전기 졸업사정 및 졸업논문 안내",
            dept="교육지원팀",
            topics=("졸업사정", "졸업요건", "졸업논문"),
        ),
        _make_catalog_notice(
            "early-grad",
            "2026학년도 전기 조기졸업 및 졸업연기 신청 안내",
            dept="교육지원팀",
            topics=("조기졸업", "졸업연기", "졸업유예"),
            conds=(Condition("신청 당해 학기까지 전과목 B0 이상"),),
        ),
        _make_catalog_notice(
            "thesis-exempt",
            "법학부 졸업논문 면제서류 제출 안내",
            dept="법학부",
            topics=("졸업논문", "면제서류"),
            conds=(Condition("면제(택1): TOEIC 800점 이상"),),
        ),
        _make_catalog_notice(
            "dorm",
            "2027학년도 1학기 행복기숙사(빛솔재) 입사자 모집",
            dept="빛솔재",
            purpose=NoticePurpose.LIFE,
            topics=("기숙사", "생활관", "빛솔재"),
        ),
        _make_catalog_notice(
            "exchange",
            "2027학년도 2학기 파견 교환학생 모집 공고",
            dept="국제교류팀",
            purpose=NoticePurpose.GLOBAL,
            topics=("교환학생", "해외파견"),
        ),
        _make_catalog_notice(
            "intern",
            "2027 상반기 현장실습 학점연계 인턴십 모집",
            dept="경력개발팀",
            purpose=NoticePurpose.CAREER,
            topics=("현장실습", "인턴십"),
            conds=(
                Condition("휴학생 참여 불가", role=Role.EXCLUDE),
                Condition("직전학기 학사경고자 제외", role=Role.EXCLUDE),
            ),
        ),
        _make_catalog_notice(
            "shuttle",
            "2027학년도 1학기 셔틀버스 운행 안내",
            dept="총무팀",
            purpose=NoticePurpose.LIFE,
            topics=("셔틀버스", "교통"),
        ),
        _make_catalog_notice(
            "breakfast",
            "2027학년도 천원의 아침밥 운영 안내",
            dept="학생복지팀",
            purpose=NoticePurpose.LIFE,
            topics=("천원의아침밥", "학생식당", "학식"),
        ),
    ]


def _seed_questions_bytes() -> dict[str, bytes]:
    rule_url = "https://rule.kw.ac.kr/lmxsrv/law/lawFullContent.do?SEQ=21&SEQ_HISTORY=675"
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
            {
                "id": qid,
                "category": category,
                "questions": [title],
                "answer": answer,
                "conditions_exceptions": conditions,
                "how_to": how_to,
                "contact_office": {"name": "교육지원팀", "phone": "02-940-5022"},
                "sources": [{"title": "학칙", "url": rule_url}],
                "confidence": "high",
                "disagreement": None,
                "last_verified": "2026-11-01",
            }
        )
    entries.append(
        {
            "id": "low-confidence-q",
            "category": "기타",
            "questions": ["비마관 주차 요금은 얼마인가요?"],
            "answer": "확인 필요",
            "conditions_exceptions": [],
            "how_to": "",
            "contact_office": {"name": "총무팀", "phone": "02-940-5000"},
            "sources": [{"title": "안내", "url": rule_url}],
            "confidence": "low",
            "disagreement": "자료가 다릅니다.",
            "last_verified": "2026-11-01",
        }
    )
    return {
        FAQ: json.dumps({"version": {}, "entries": entries}, ensure_ascii=False).encode("utf-8"),
        LINKS: json.dumps({"links": {}}).encode("utf-8"),
    }


def _seed_retake_rules(container) -> None:
    clause = (
        "제46조의4(재수강) C+ 이하 성적을 취득한 과목 중 동일과목으로 인정하는 교과목을 "
        "2회에 한하여 재수강할 수 있다. 단 재학 중 최대 8과목까지 가능하다."
    )
    result_clause = (
        "제46조의5(성적) ① 재수강으로 취득한 성적이 재수강 이전 성적보다 낮더라도 "
        "가장 최근에 이수한 성적 및 학점만을 취득한 것으로 인정한다."
    )
    guide_text = (
        "재수강제도 신설 및 실시 "
        "1) 재수강 조건 : C+ 이하 교과목 중 동일과목으로 인정하는 교과목을 "
        "2회에 한하여 재수강 가능. "
        "2) 재수강 제한 범위 : 재학 중 최대 8과목(단, F 또는 NP 학점은 과목 수에서 제외). "
        "3) 취득 성적 제한 : 재수강 후 취득 성적 제한 없음(2020학년도 1학기부터 적용)."
    )
    repo = container.rules._repo
    repo.save(RuleText(LAW, "학칙 제46조의4", "https://rule.kw.ac.kr/1", clause, "2026-12-28"))
    repo.save(
        RuleText(
            LAW_RESULT, "학칙 제46조의5", "https://rule.kw.ac.kr/2", result_clause, "2026-12-28"
        )
    )
    repo.save(
        RuleText(ENROLL, "수강신청 규정 제7조", "https://rule.kw.ac.kr/3", clause, "2026-12-28")
    )
    repo.save(RuleText(GUIDE, "성적평가 안내", "https://www.kw.ac.kr/g", guide_text, "2026-12-28"))
    repo.save(RuleText(OFFICE, "교육지원팀", "https://www.kw.ac.kr/o", "02-940-5022", "2026-12-28"))


@pytest.fixture(scope="module")
def search_client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    base = tmp_path_factory.mktemp("unified_search")
    cfg = AppConfig(
        app_name="bimadi",
        port=3000,
        data_dir=base,
        static_dir=base / "static",
        build_sha="test",
        environment="dev",
        public_base_url="https://bimadi.app",
        old_public_urls=(),
        session_secret="test-session-secret-not-for-prod-123456",
        sync_enabled=False,
        ai_daily_call_cap=250,
        ai_backfill_cap=0,
        anthropic_api_key="",
        anthropic_model="claude-sonnet-5-6",
        admin_token="",
        admin_port=0,
        tells_moved_deadlines=False,
        follows_deadline_ids=False,
        kw_campus_data_url="",
        crawl_relay_url="",
        crawl_relay_token="",
        crawl_relay_cert="",
        kakao_client_id="",
        kakao_client_secret="",
        kakao_redirect_uri="https://bimadi.app/api/v1/auth/kakao/callback",
        testing=True,
    )
    app = create_app(cfg)
    container = app.state.container
    container.notice_repo.upsert_many(_catalog_notices())
    container.questions._repo.replace(1, _seed_questions_bytes())
    _seed_retake_rules(container)

    past_repo = SqlitePastNoticeRepository(container.db)
    # 문주장학재단은 아직 올해 공지가 없고, 국가장학금은 이미 열려 있어 예정 공지에서 빠져야 한다
    past_rows = []
    for yr in (2024, 2025, 2026):
        title_m = f"{yr}학년도 문주장학재단 신규장학생 선발 안내"
        past_rows.append(
            (
                "kw-notice",
                PastNotice(
                    f"past-munju-{yr}",
                    title_m,
                    "학생복지팀",
                    f"https://www.kw.ac.kr/m/{yr}",
                    f"{yr}-01-15",
                    series_key(title_m),
                    benefit_text="200만원",
                ),
            )
        )
        title_n = f"{yr}학년도 1학기 국가장학금 1차 신청 안내"
        past_rows.append(
            (
                "kw-notice",
                PastNotice(
                    f"past-nat-{yr}",
                    title_n,
                    "학생복지팀",
                    f"https://www.kw.ac.kr/n/{yr}",
                    f"{yr}-01-10",
                    series_key(title_n),
                ),
            )
        )
    past_repo.add_all(past_rows)
    return TestClient(app)


def test_unified_search_satisfies_thirty_student_queries(search_client: TestClient) -> None:
    fixture = Path(__file__).parent / "fixtures" / "student_queries.json"
    cases = [
        c
        for c in json.loads(fixture.read_text(encoding="utf-8"))
        if "notices" in c and "situations" in c
    ]
    assert len(cases) >= 30

    for case in cases:
        query = case["query"]
        res = search_client.get("/api/v1/search", params={"q": query}).json()
        got_notices = [n["id"] for n in res["notices"]]
        got_situations = [f"{s['theme']}/{s['id']}" for s in res["situations"]]
        got_questions = [q["id"] for q in res["questions"]]

        expected_notices = case["notices"]
        expected_tab = case.get("tab_notices", expected_notices)
        if expected_notices:
            assert any(nid in got_notices for nid in expected_notices), (query, got_notices)
            assert res["in_conditions_only"] is False, query
        elif expected_tab:
            # `토익`처럼 조건에만 적힌 공지는 질문 탭이 먼저 열리고 공지 탭에서 볼 수 있다
            assert res["in_conditions_only"] is True, query
            assert res["has_title_notice"] is False, query
            assert any(nid in got_notices for nid in expected_tab), (query, got_notices)
        elif case.get("allow_passing"):
            # 제목·조건 일치가 없어 스친 공지가 남더라도 제목 일치로 보지 않아 질문 탭이 먼저 열린다
            assert res["has_title_notice"] is False, query
        else:
            assert got_notices == [], (query, got_notices)

        tab_res = search_client.get("/api/v1/notices", params={"q": query}).json()
        tab_notices = [n["id"] for n in tab_res["items"]]
        if expected_tab:
            assert any(nid in tab_notices for nid in expected_tab), (query, tab_notices)
            assert res["counts"]["notice"] == len(tab_notices), query
        elif case.get("allow_passing"):
            assert res["counts"]["notice"] == len(tab_notices), query
        else:
            assert tab_notices == [], (query, tab_notices)
            assert res["counts"]["notice"] == 0, query

        for forbidden in case.get("forbid_notices", ()):
            assert forbidden not in got_notices, (query, got_notices)
            assert forbidden not in tab_notices, (query, tab_notices)

        expected_situations = case["situations"]
        if expected_situations:
            assert any(sk in got_situations[:2] for sk in expected_situations), (
                query,
                got_situations,
            )
        else:
            assert got_situations == [], (query, got_situations)

        expected_questions = case["expected"]
        if expected_questions:
            assert any(qid in got_questions[:3] for qid in expected_questions), (
                query,
                got_questions[:5],
            )


def test_unified_search_short_answers_upcoming_and_keeps_no_query_trace(
    search_client: TestClient,
) -> None:
    b0 = search_client.get("/api/v1/search", params={"q": "B0 재수강"}).json()
    assert "answer" not in b0
    # 제목·조건에 재수강 공지가 없으면 스친 글만 남고 질문 탭이 먼저 열린다
    assert b0["has_title_notice"] is False
    retake_q = next(q for q in b0["questions"] if q["id"] == "grade-retake-eligibility")
    assert "C+ 이하" in retake_q["short"]

    # 확인이 필요한 답(`confidence == "low"`)은 답 줄을 비운다
    unsure = search_client.get("/api/v1/search", params={"q": "비마관 주차 요금"}).json()
    unsure_q = next(q for q in unsure["questions"] if q["id"] == "low-confidence-q")
    assert unsure_q["short"] == ""

    # 제목에 든 공지가 있으면 has_title_notice가 참이라 공지 탭이 먼저 열린다
    nat = search_client.get("/api/v1/search", params={"q": "국장"}).json()
    assert nat["has_title_notice"] is True
    assert all("국가장학금" not in u["name"] for u in nat["upcoming"])

    # 예정 공지: 문주장학재단은 나오고, 이미 열려 있는 국가장학금은 빠진다
    munju = search_client.get("/api/v1/search", params={"q": "문주장학"}).json()
    assert [u["id"] for u in munju["upcoming"]] == ["past-munju-2026"]

    # 오타 교정 및 exact=1
    typo = search_client.get("/api/v1/search", params={"q": "wkdgkrrma"}).json()
    assert typo["corrected"] == "장학금" and typo["counts"]["notice"] > 0
    exact = search_client.get("/api/v1/search", params={"q": "wkdgkrrma", "exact": "true"}).json()
    assert exact["corrected"] == "" and exact["counts"]["notice"] == 0

    # 검색어는 DB 어디에도 저장하지 않는다
    secret = "절대남지않을검색어"
    search_client.get("/api/v1/search", params={"q": secret})
    db_path = search_client.app.state.container.config.db_path
    with sqlite3.connect(db_path) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            for row in conn.execute(f"SELECT * FROM {table}"):
                assert secret not in str(tuple(row)), table


def test_engine_returns_places_and_policy_keeps_title_then_condition_then_mentioned() -> None:
    """엔진은 맞은 자리를 모두 실어 보내고, 정책이 제목 -> 조건 -> 스침 차례로 세운다."""
    from app.domain.search import Place

    kit = build_search(
        {
            "title-toeic": {"title": "토익 모의고사 안내", "topics": "토익"},
            "cond-toeic": {
                "title": "졸업논문 면제서류 안내",
                "conditions": "TOEIC 800점 이상",
            },
            "body-toeic": {"title": "도서관 이용 안내", "body": "토익 책 대출."},
        }
    )
    res = kit.engine.search("토익")
    assert list(res.scores) == ["title-toeic", "cond-toeic", "body-toeic"]
    assert res.places["title-toeic"] is Place.AS_TYPED
    assert res.places["cond-toeic"] is Place.IN_CONDITIONS
    assert res.places["body-toeic"] is Place.MENTIONED
    assert res.in_conditions_only is False

    # 본문에만 있어도 찾는다
    only_body = build_search({"opic": {"title": "어학 안내", "body": "오픽 IH 제출"}})
    body_res = only_body.engine.search("오픽")
    assert set(body_res.scores) == {"opic"}
    assert body_res.places["opic"] is Place.MENTIONED

    # 복합어에서 핵심어가 제목에 있고 다른 말이 본문에 있으면 버리지 않는다
    compound = build_search(
        {
            "national": {
                "title": "2027학년도 1학기 국가장학금 1차 신청 안내",
                "topics": "국가장학금 장학금",
                "summary": "계절학기 재수강 시 이수학점 주의",
                "body": "계절학기 재수강 주의",
            }
        }
    )
    comp_res = compound.engine.search("국가장학금 재수강")
    assert set(comp_res.scores) == {"national"}

    # 재수강 공지가 제목에 있으면 국가장학금은 그 뒤에 선다
    retake_with_title = build_search(
        {
            "retake": {"title": "2027학년도 1학기 재수강 신청 안내"},
            "national": {
                "title": "2027학년도 1학기 국가장학금 1차 신청 안내",
                "summary": "계절학기 재수강 시 주의",
                "body": "계절학기 재수강 주의. 재수강.",
            },
        }
    )
    assert list(retake_with_title.engine.search("재수강").scores) == ["retake", "national"]


def test_g_time_and_must_word_rules() -> None:
    """../G의 연도, 학기, 차수 필터와 취소·발표·결과 필수 규칙."""
    g_titles = {
        "national": "2027학년도 1학기 국가장학금 1차 신청 안내",
        "dorm_1": "2027학년도 1학기 기숙사 1차추가모집 안내",
        "dorm": "행복기숙사 입사자 모집",
        "leave": "2027학년도 1학기 휴학 일정 안내",
        "graduate": "2026학년도 전기 2차 졸업사정 안내",
        "double": "2027학년도 1학기 다전공 신청 안내",
        "scholar_result": "2027학년도 1학기 장학금 합격 발표",
        "battery": "2차전지 특강 1차 모집",
    }
    kit = build_search({k: {"title": v} for k, v in g_titles.items()})
    assert set(kit.engine.search("26년 휴학").scores) == set()
    assert set(kit.engine.search("27년 휴학").scores) == {"leave"}
    assert set(kit.engine.search("2학기 휴학").scores) == set()
    assert set(kit.engine.search("2차 국가장학금").scores) == set()
    assert set(kit.engine.search("2차 졸업사정").scores) == {"graduate"}
    assert set(kit.engine.search("2차전지 특강").scores) == {"battery"}
    assert set(kit.engine.search("2차 전지 특강").scores) == {"battery"}
    assert "dorm_1" not in kit.engine.search("기숙사 2차").scores
    assert "dorm" in kit.engine.search("기숙사 2차").scores
    assert set(kit.engine.search("기숙사 발표").scores) == set()
    assert set(kit.engine.search("다전공 취소").scores) == set()
    assert set(kit.engine.search("국가장학금 결과").scores) == set()


def test_the_body_answers_and_a_repeated_word_comes_first() -> None:
    kit = build_search(
        {
            "about": {"title": "수강신청 공고", "body": "수강포기 기간. 수강포기 방법"},
            "once": {"title": "행사 안내", "body": "수강포기"},
        }
    )
    assert list(kit.engine.search("수포").scores) == ["about", "once"]


@pytest.mark.parametrize(
    ("query", "found"),
    [
        # 학기를 줄여 적은 말과 연도를 줄여 적은 말
        ("26-2 비교과", {"short"}),
        ("2026학년도 2학기 비교과", {"short"}),
        ("27-1 휴학", {"leave"}),
        ("2026-1 휴학", set()),
        ("26년 졸업사정", {"check"}),
        ("25년도 인턴", {"toss"}),
        ("2027년에 휴학", {"leave"}),
        ("2026-1분기 비교과", set()),
        # 철과 붙여 쓴 말
        ("겨울 계절학기", {"winter"}),
        ("겨울계절학기", {"winter"}),
        ("동계 계절학기", {"winter"}),
        ("해동 장학금", {"haedong"}),
        # 영문은 온전한 낱말로, 이음표와 상관없이
        ("kmooc", {"mooc"}),
        ("K-MOOC", {"mooc"}),
        ("opic", {"lang"}),
        ("c++", {"code"}),
        ("C#", {"sharp"}),
        ("c", {"code", "sharp", "plan"}),
        ("mooc 특강", {"mooc"}),
        # 조사가 붙은 말. 질문에 적힌 `기숙사에서`는 낱말이 아니다
        ("기숙사에서", {"dorm"}),
        ("창업가", {"founder"}),  # `창업`이 아니다
        ("등록", {"desk"}),  # `학적/등록/상담`
        # `지원한다. 전공은`은 `다전공`이 아니다
        ("다전공", set()),
    ],
)
def test_keywords_find_every_notice_that_says_them(query: str, found: set[str]) -> None:
    titles = {
        "short": "2026-2 참빛핵심역량 비교과인증제 안내",
        "leave": "2027학년도 1학기 휴학 일정 안내",
        "check": "2026학년도 전기 졸업사정 안내",
        "toss": "토스 25년도 인턴 모집",
        "winter": "2026학년도 동계 계절수업 안내",
        "haedong": "해동과학문화재단 해동장학생 선발",
        "mooc": "K-MOOC 로봇 특강",
        "lang": "오픽 시험 안내",
        "code": "C++ 스터디 모집",
        "sharp": "C#을 배우는 모임",
        "plan": "참빛설계 C반 안내",
        "dorm": "행복기숙사 입사자 모집",
        "founder": "청년 창업가 모임",
        **{f"startup{n}": f"{n}번째 창업 특강" for n in range(12)},
        "desk": "창구 안내",
    }
    notices = {key: {"title": title} for key, title in titles.items()}
    notices["desk"]["body"] = "학적/등록/상담관리"
    notices["plan"]["body"] = "참가비를 지원한다. 전공은 상관없다."
    kit = build_search(notices, asked=["기숙사에서 전기장판을 쓸 수 있나요?"])
    assert set(kit.engine.search(query).scores) == found


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("2026-2 특강", "2026 2학기 특강"),
        ("26-1학기 특강", "2026 1학기 특강"),
        ("2021-2자격증", "2021 2학기 자격증"),
        ("25학년도 특강", "2025학년도 특강"),
        ("2026-1-3 특강", "2026 1 3 특강"),
        ("2023-1차 특강", "2023 1차 특강"),
        ("02-2626-2 특강", "02 2626 2 특강"),
        ("2026-2027 특강", "2026 2027 특강"),
        ("21년간 특강", "21년간 특강"),
        ("2026-1분기 특강", "2026 1분기 특강"),
        ("1/25-2/3 특강", "1/25 2/3 특강"),
        ("26-2주차 특강", "26 2주차 특강"),
        ("12. 28 - 1. 8 특강", "12 28 1 8 특강"),
        ("2024 -1학기 특강", "2024 1학기 특강"),
        ("28년 역사 특강", "28년 역사 특강"),
        ("20년 기념 특강", "20년 기념 특강"),
        ("#C#과 it#취업", "c#과 it 취업"),
    ],
)
def test_only_a_shortened_term_is_read_as_a_term(text: str, read: str) -> None:
    assert Normalizer().text(text) == read


@pytest.mark.parametrize(
    ("query", "titles"),
    [
        ("장학금", ["교내 장학금 신청 접수 기간 안내와 유의 사항", "장학생 선발"]),
        ("겨울", ["겨울 특강 참가자 모집 안내와 유의 사항", "동계 특강"]),
        ("동계", ["동계 특강 참가자 모집 안내와 유의 사항", "겨울 특강"]),
        ("2027학년도", ["2027학년도 재입학 전형 안내와 유의 사항", "2027년 선발"]),
        ("2027년", ["2027년 선발 계획 안내와 유의 사항", "2027학년도 전형"]),
        ("겨울 장학금", ["겨울 장학금 신청 접수 기간 안내와 유의 사항", "동계 장학생"]),
    ],
)
def test_titles_with_the_typed_word_come_before_titles_that_mean_it(
    query: str, titles: list[str]
) -> None:
    others = [f"다른 공지 {n}" for n in range(8)]
    kit = build_search({t: {"title": t} for t in [*reversed(titles), *others]})
    assert list(kit.engine.search(query).scores) == titles


def test_a_word_written_together_also_finds_it_written_apart() -> None:
    kit = build_search(
        {
            "apart": {"title": "취업 특강", "body": "지원 방법"},
            "together": {"title": "설명회", "body": "취업지원 안내"},
        },
        ["취업 지원"],
    )
    assert list(kit.engine.search("취업지원").scores) == ["apart", "together"]


def test_a_rare_inflected_title_word_is_read_as_its_noun() -> None:
    """`특강이 열립니다`라는 제목이 하나 있어도 `특강이`는 `특강`을 찾는 말이다."""
    titles = [*(f"{n}번째 특강" for n in range(12)), "특강이 열립니다", "전문 강사", "전문가 초청"]
    kit = build_search({t: {"title": t} for t in titles})
    assert len(kit.engine.search("특강이").scores) == 13
    assert set(kit.engine.search("전문가").scores) == {"전문가 초청"}


def test_body_only_matches_stand_behind_even_closed_title_matches(client: TestClient) -> None:
    store_one(client, "970001", "캡스톤 연구실 배정", "2026-12-01T18:00")
    store_one(client, "970002", "로봇 교육생 모집", "2027-01-20T18:00", body_text="캡스톤 우대")
    found = client.get("/api/v1/notices", params={"q": "캡스톤"}).json()["items"]
    mine = [n["id"] for n in found if n["id"] in {"970001", "970002"}]
    assert mine == ["970001", "970002"]
    everything = client.get("/api/v1/search", params={"q": "캡스톤"}).json()
    assert "970002" in everything["passing_ids"]
    assert "970001" not in everything["passing_ids"]


def test_short_answer_guard_keeps_conditions_and_removes_middle_dots() -> None:
    """짧은 답이 숫자, 적용 학기, ~이면/~만/~외 조건을 빠뜨리면 결론 첫 문장을 쓴다."""
    from app.domain.short_answer import ShortAnswerGuard

    guard = ShortAnswerGuard()
    # 평점 3.5 이상 조건 누락
    assert (
        guard.choose(
            "3학점 더 신청할 수 있어요 (2017학번부터)",
            "2017학번부터는 직전학기 평점평균이 3.5 이상이면 3학점을 더 신청할 수 있습니다.",
        )
        == "2017학번부터는 직전학기 평점평균이 3.5 이상이면 3학점을 더 신청할 수 있습니다."
    )
    # 선택 불가 학과 예외(~아니면) 누락
    assert (
        guard.choose(
            "인원 제한 없이 원하는 곳을 골라요",
            "학과별 인원 제한이 없어, 선택 불가 학과가 아니면 본인이 원하는 곳을 고릅니다.",
        )
        == "학과별 인원 제한이 없어, 선택 불가 학과가 아니면 본인이 원하는 곳을 고릅니다."
    )
    # 적용 학기 누락
    assert (
        guard.choose(
            "이월되지 않고 날짜에 따라 환불돼요",
            "2027학년도 1학기부터는 낸 등록금이 이월되지 않고 휴학한 날에 따라 돌려받습니다.",
        )
        == "2027학년도 1학기부터는 낸 등록금이 이월되지 않고 휴학한 날에 따라 돌려받습니다."
    )
    # 연도 누락
    assert (
        guard.choose(
            "국가근로는 1월 7일까지 신청해요",
            "국가근로는 한국장학재단에서 2027년 1월 7일까지 신청합니다.",
        )
        == "국가근로는 한국장학재단에서 2027년 1월 7일까지 신청합니다."
    )
    # 가운뎃점 제거
    cleaned = guard.choose(
        "복지관 204호 인권·성평등상담실이에요",
        "복지관 204호 인권·성평등상담실에서 합니다.",
    )
    assert "·" not in cleaned


def test_review_item_4_and_grad_default_situation(search_client: TestClient) -> None:
    """전과목, 연전, 공모전, B0 재수강 횟수, 졸업 기본 상황 회귀 시험."""
    jeongwamok = search_client.get("/api/v1/search", params={"q": "전과목"}).json()
    assert jeongwamok["questions"] == []

    yeonjeon = search_client.get("/api/v1/search", params={"q": "연전"}).json()
    assert any(q["id"] == "multi-linked-major" for q in yeonjeon["questions"])

    contest = search_client.get("/api/v1/search", params={"q": "공모전"}).json()
    contest_ids = [q["id"] for q in contest["questions"]]
    assert "transfer-free-major-advisor" not in contest_ids

    retake_limit = search_client.get("/api/v1/search", params={"q": "B0 재수강 횟수"}).json()
    limit_ids = [q["id"] for q in retake_limit["questions"][:2]]
    assert "grade-credit-withdrawal" not in limit_ids
    assert "grade-retake-limit" in limit_ids

    grad = search_client.get("/api/v1/search", params={"q": "졸업"}).json()
    grad_sits = [f"{s['theme']}/{s['id']}" for s in grad["situations"][:2]]
    assert "grad/finish" in grad_sits


def test_search_runs_under_fifteen_sql_queries_without_rebuilding_indexes(
    search_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """캐시 워밍업 후 검색 1회당 DB 조회 15회 미만, FieldIndex 재구축 0회."""
    from app.domain.search import FieldIndex

    c = search_client.app.state.container
    search_client.get("/api/v1/search", params={"q": "국장"})

    sql_count = 0
    orig_open = c.db._open_raw

    class CountingConn:
        def __init__(self, inner) -> None:
            self._inner = inner

        def execute(self, sql, *args, **kwargs):
            nonlocal sql_count
            sql_count += 1
            return self._inner.execute(sql, *args, **kwargs)

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, *args):
            return self._inner.__exit__(*args)

    monkeypatch.setattr(c.db, "_open_raw", lambda: CountingConn(orig_open()))

    built = 0
    orig_init = FieldIndex.__init__

    def counted_init(self, *args, **kwargs):
        nonlocal built
        built += 1
        return orig_init(self, *args, **kwargs)

    monkeypatch.setattr(FieldIndex, "__init__", counted_init)

    for query in ("국장", "재수강", "토익", "없는말zzzz"):
        sql_count = 0
        built = 0
        res = search_client.get("/api/v1/search", params={"q": query})
        assert res.status_code == 200
        assert sql_count < 15, (query, sql_count)
        assert built == 0, (query, built)


def test_a_deadline_for_foreigners_is_not_shown_as_everyones(client: TestClient) -> None:
    """찾기는 목록을 한 번만 읽어 가이드에 넘긴다. 그 목록에는 외국인 전용 공지도 있다."""
    container = client.app.state.container  # type: ignore[attr-defined]
    title = "2027학년도 1학기 국가장학금 1차 신청 안내"
    store_one(client, "all", title, "2027-01-20T18:00")
    store_one(client, "abroad", f"[외국인유학생] {title}", "2027-01-05T18:00")
    cards = container.feed_service.source_cards()
    dates = container.guide.situation_dates(["tuition/national"], None, cards=cards)
    assert dates["tuition/national"]["when"]["ends_at"] == "2027-01-20T18:00"


@pytest.mark.parametrize(
    "word",
    [
        *("장학금", "국장", "겨울", "휴학", "2027", "2학기", "1차", "c++", "ai", "휴학신청"),
        *("전과", "없는말", "기숙사에서", "국가 장학금", "장학금 신청", "학"),
    ],
)
def test_counting_a_word_agrees_with_searching_for_it(word: str) -> None:
    """자동 완성은 점수를 매기지 않고 센다. 검색이 내는 수와 같아야 한다."""
    bodies = {"national": "겨울 장학금. C++", "fair": "장학금 신청 안내", "leave": "전과목 휴학"}
    notices = {key: {"title": t, "body": bodies.get(key, "")} for key, t in TITLES.items()}
    kit = build_search(notices, ["장학금 신청"])
    assert kit.engine.count(word) == len(kit.engine.search(word, exact=True).scores)


def test_the_door_opens_when_search_is_ready_or_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """켜지자마자 온 검색이 준비를 기다리지 않게 한다. 준비가 실패하거나 길어져도 문은 연다."""
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    config = replace(AppConfig.from_env(), testing=False, sync_enabled=False)
    steps: list[str] = []

    def opened_after(warm: Callable[..., None]) -> None:
        app = create_app(config)
        monkeypatch.setattr(app.state.container, "warm_screens", warm)
        with TestClient(app) as client:
            assert client.get("/healthz").status_code == 200
            steps.append("열림")

    def works(opened: Callable[[], None]) -> None:
        steps.append("준비")
        opened()

    def fails(_opened: Callable[[], None]) -> None:
        raise RuntimeError

    opened_after(works)
    assert steps == ["준비", "열림"]
    opened_after(fails)
    monkeypatch.setattr("app.api.app_factory.OPEN_BY_S", 0.05)
    opened_after(lambda _opened: time.sleep(0.5))
    assert steps.count("열림") == 3
