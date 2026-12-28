"""홈에 서는 공지: 사본의 대표, 다른 학과의 글, 외국인 전용 글. 제목은 실제 공지의 것이다."""

from __future__ import annotations

from datetime import date
from itertools import permutations
from time import perf_counter

import pytest
from fastapi.testclient import TestClient

from app.domain.eligibility import About, Condition, EligibilityCriteria, Fit, Role
from app.domain.notice import Notice
from app.domain.notice_audience import is_for_most_students
from app.domain.ranking import NoticeDeduplicator
from tests.support.notices import due, make_notice, store
from tests.support.people import student

pytestmark = pytest.mark.today("2026-12-29")
DAY = due("신청", "2027-01-04")


def _post(uid: str, title: str, department: str = "산학협력단", *days, **more) -> Notice:
    board = "kw-notice" if uid.isdigit() else uid.rsplit("-", 1)[0]
    return make_notice(uid, title, *days, department=department, source_board=board, **more)


def _merged(*posts: Notice, **who: object) -> dict[str, set[str]]:
    me = student(**who) if who else None
    return {
        n.id: {s.notice_id for s in n.merged_sources}
        for n in NoticeDeduplicator().merge(list(posts), me)
    }


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (
            "[취업] [현대건설/신입채용] 2026년 하반기 현대건설 신입사원 채용 (~9/29(화)까지)",
            "[취업] [현대건설/외국인 전형] 2026년 하반기 현대건설 신입사원 채용 (~9/29(화)까지)",
        ),
        (
            "[도봉구청년창업센터] 모두의 창업 프로젝트 2기 설명회",
            "[구리시청년내일센터] 모두의 창업 프로젝트 2기 설명회",
        ),
        (
            "[교원 대상] [한국연구재단] 2026년 융합 교육과정 수기 공모전 안내",
            "[학생 대상] [한국연구재단] 2026년 융합 교육과정 수기 공모전 안내",
        ),
        (
            "[학부] 2027학년도 1학기 등록금 납부 안내",
            "[대학원] 2027학년도 1학기 등록금 납부 안내",
        ),
        ("[KT] 2027 상반기 신입사원 채용", "[KT DS] 2027 상반기 신입사원 채용"),
    ],
)
@pytest.mark.parametrize("days", [(), (DAY,)])
def test_posts_that_name_someone_else_in_the_tag_stay_apart(
    one: str, other: str, days: tuple
) -> None:
    assert (
        len(_merged(_post("1", one, "산학협력단", *days), _post("2", other, "산학협력단", *days)))
        == 2
    )


@pytest.mark.parametrize(
    ("one", "other"),
    [
        # 부서와 갈래는 옮긴 곳이 붙인 말이다
        ("[대학혁신지원사업] 2026 취업박람회 개최 안내", "[경력개발팀]2026 취업박람회 개최 안내"),
        ("[KIAT] 청년 뉴턴 2026 행사 안내", "[로봇특성화대학사업단] 청년 뉴턴 2026 행사 안내"),
        ("[취업] [원익그룹] 2026 원익그룹 신입공채", "[홍보] 2026 원익그룹 신입공채"),
        ("[LG전자] 2026 K-뉴딜 아카데미 2기", "[Let's Grow with LG전자] 2026 K-뉴딜 아카데미 2기"),
        # 머리말이 곧 이름인 글
        (
            "[현대자동차그룹 자율주행챌린지 2027] 참가자 모집",
            "[교외] 현대자동차그룹 자율주행챌린지 2027 참가자 모집 안내",
        ),
        (
            "[일반] [CJ제일제당] 2026 하반기 신입사원 모집",
            "[CJ제일제당] 2026 하반기 신입사원 모집 안내",
        ),
    ],
)
def test_one_post_with_different_tags_is_one_card(one: str, other: str) -> None:
    assert len(_merged(_post("1", one), _post("2", other))) == 1


def test_two_departments_with_their_own_days_stay_apart() -> None:
    title = "2026학년도 전기 졸업종합시험 신청"
    ours = _post("dept-biz-1", f"[학사] [경영학부] {title}", "경영대학", DAY)
    theirs = _post("dept-biz-2", f"[학사] [국제통상학부] {title}", "경영대학")
    assert len(_merged(ours, theirs)) == 2


def test_copies_find_each_other_in_any_order() -> None:
    posts = [
        _post("1", "[도봉센터] 모두의 창업 프로젝트 설명회 참가 안내", "산학협력단", DAY),
        _post("2", "[구리센터] 모두의 창업 프로젝트 설명회 참가", "산학협력단", DAY),
        _post("3", "[도봉센터] 2027 모두의 창업 프로젝트 설명회 참가", "산학협력단", DAY),
    ]
    assert [len(_merged(*order)) for order in permutations(posts)] == [2] * 6


def test_my_department_then_the_school_stands_for_the_copies() -> None:
    title = "2026학년도 전기(2027. 2.) 졸업연기 및 조기졸업 신청 안내"
    posts = [
        _post("dept-snme-1", title, "전자재료공학과"),
        _post("dept-biz-1", f"[학사] [국제통상학부] {title}", "경영대학"),
        _post("dept-biz-2", f"[학사] [경영학부] {title}", "경영대학"),
        _post("10", title, "교육지원팀"),
    ]
    business = {"department": "경영학부", "college": "경영대학"}
    assert list(_merged(*posts, **business)) == ["dept-biz-2"]
    assert list(_merged(*posts, department="법학부", college="정책법학대학")) == ["10"]
    assert list(_merged(*posts)) == ["10"]


ERICA = "[공학교육혁신센터] 한양대 ERICA 주관 비교과 프로그램(1월) 참가자 모집"


@pytest.fixture
def notices() -> list[Notice]:
    return [
        _post("dept-electric-933", ERICA, "전기공학과", DAY),
        _post("53831", ERICA, "공학교육혁신센터", DAY),
        # 본부 글에는 마감이 없어 학과 글이 대표가 된다
        _post("dept-electric-928", "Web app 빌드업 챌린지(~1/4)", "전기공학과", DAY),
        _post("53809", "Web app 빌드업 챌린지", "공학교육혁신센터"),
        _post("dept-electric-932", "전력전자 겨울방학 교육 프로그램 공지", "전기공학과", DAY),
        _post("dept-grad-71036", "[입학] 2027학년도 1학기 재입학 신청기간 안내", "일반대학원", DAY),
        # 우리 학과 글에는 마감이 없어 다른 학과 글이 대표가 된다
        _post("dept-electric-939", "2027년 기업 맞춤형 반도체 취업전략 과정 안내", "전기공학과"),
        _post("dept-ee-1", "2027년 기업 맞춤형 반도체 취업전략 과정 안내", "전자융합공학과", DAY),
        _post(
            "dept-grad-71033",
            "[입학] 2027학년도 전기 학석사연계과정 지원 학생 모집",
            "일반대학원",
            DAY,
        ),
        _post(
            "dept-grad-71026", "[취업·진로·외부기관] 2027 IMEC 인턴십 모집 안내", "일반대학원", DAY
        ),
        _post("dept-biz-2559", "[학사] [국제통상학부] 졸업종합시험 결과", "경영대학"),
        _post("dept-biz-2600", "경영대학 학생회 간담회 안내", "경영대학"),
        _post("53929", "2026학년도 2학기 글로벌인재트랙 인증제 신청 안내", "인제니움대학", DAY),
        _post("53269", "2026학년도 2학기 수학클리닉 안내", "자연과학대학"),
        # 인제니움학부대학은 교양을 맡는다. 제 학과의 글에는 학과 이름을 단다
        _post("dept-ingenium-131", "[대학혁신사업] 2026-2 글쓰기경진대회 안내", "인제니움학부대학"),
        _post(
            "dept-ingenium-123", "[자율전공학부] 2027학년도 신입생 학사 안내", "인제니움학부대학"
        ),
    ]


EVERYONE = {
    ERICA,
    "Web app 빌드업 챌린지(~1/4)",
    "2026학년도 2학기 글로벌인재트랙 인증제 신청 안내",
}
EVERYONE |= {"2026학년도 2학기 수학클리닉 안내", "[대학혁신사업] 2026-2 글쓰기경진대회 안내"}
# 대학원 게시판이라도 바깥의 모집과 학석사연계과정은 학부생에게 보인다
GRADUATE_BOARD = {
    "[입학] 2027학년도 전기 학석사연계과정 지원 학생 모집",
    "[취업·진로·외부기관] 2027 IMEC 인턴십 모집 안내",
}


@pytest.mark.parametrize(
    ("department", "also"),
    [
        ("", set()),
        ("전자공학과", GRADUATE_BOARD),
        (
            "전기공학과",
            GRADUATE_BOARD
            | {
                "전력전자 겨울방학 교육 프로그램 공지",
                "2027년 기업 맞춤형 반도체 취업전략 과정 안내",
            },
        ),
        ("자율전공학부", GRADUATE_BOARD | {"[자율전공학부] 2027학년도 신입생 학사 안내"}),
        ("경영학부", GRADUATE_BOARD | {"경영대학 학생회 간담회 안내"}),
        (
            "국제통상학부",
            GRADUATE_BOARD
            | {"경영대학 학생회 간담회 안내", "[학사] [국제통상학부] 졸업종합시험 결과"},
        ),
    ],
)
def test_home_gets_school_posts_and_mine_only(
    client: TestClient, notices: list[Notice], department: str, also: set[str]
) -> None:
    store(client, *notices)
    if department:
        client.post("/api/v1/auth/quick-start", json={"department": department, "grade": 3})
    items = client.get("/api/v1/notices", params={"purpose": "all"}).json()["items"]
    ours = {n.title for n in notices} - {"Web app 빌드업 챌린지"}  # 마감이 있는 사본에 합쳐진다
    assert {n["title"] for n in items if not n["is_elsewhere"]} & ours == EVERYONE | also
    assert {n["title"] for n in items} & ours == ours  # 공지 목록에는 모두 있다


def _asks(*conditions: Condition, title: str = "장학생 선발 안내") -> Notice:
    return _post("1", title, eligibility=EligibilityCriteria(conditions=conditions))


@pytest.mark.parametrize(
    "condition",
    [
        Condition("국내 학교의 한국인, 외국인 학생"),
        Condition("만 18세 이상 한국인, 외국인"),
        Condition("대한민국 국적자 또는 외국인등록증 소지자"),
        Condition("브루나이 기준 외국인 학생"),
        Condition("내·외국인 재학생"),
        Condition("한국인 재학생(외국인 유학생 별도 모집)"),
        Condition("내국인 및 외국인 유학생(별도 전형)"),
        Condition("내외국인 학부 재학생"),
        Condition("유학생 멘토로 활동할 재학생"),
        Condition("외국인 유학생과 교류하고 싶은 재학생"),
        Condition("해외 유학생 파견 희망자"),
        Condition("외국인 유학생에게 한국어를 가르치는 데 관심 있는 학생"),
        Condition("외국인 유학생을 도울 의지가 있는 학생"),
        Condition("외국인 학생의 모국어 관련 강좌 수강 불가", role=Role.EXCLUDE),
        Condition("외국인 유학생은 TOPIK 4급 이상"),
        Condition("외국인 유학생 TOPIK 4급", program="졸업논문 면제"),
    ],
)
def test_a_word_about_foreigners_does_not_hide_a_post_for_koreans(condition: Condition) -> None:
    assert is_for_most_students(_asks(condition))


def test_posts_only_for_foreigners_still_leave_the_list() -> None:
    assert not is_for_most_students(_asks(Condition("학부 외국인 학생")))
    assert not is_for_most_students(_asks(Condition("외국인 유학생 (내국인 지원 불가)")))
    assert not is_for_most_students(_asks(Condition("멘토링을 받을 외국인 유학생")))
    assert not is_for_most_students(_asks(Condition("국내 외국인 유학생")))
    assert not is_for_most_students(_asks(Condition("외국인 유학생을 대상으로 한다")))
    assert not is_for_most_students(_asks(Condition("유학생 멘토링 참여 희망 유학생")))
    assert not is_for_most_students(_asks(Condition("외국인 학생만 신청, 한국인 불가")))
    assert not is_for_most_students(_asks(title="2027학년도 1학기 외국인 유학생 수강신청 공고"))
    old = EligibilityCriteria(tags=("외국인 유학생",))
    assert not is_for_most_students(_post("1", "멘토링 안내", eligibility=old))


def test_a_long_run_of_amounts_in_a_title_is_read_quickly() -> None:
    began = perf_counter()
    _merged(_post("1", "공모전 참가 안내 (1/5" + " 1만 원" * 40 + " x)"))
    assert perf_counter() - began < 1


CHECKUP = "광운대학교 2026학년도 참빛핵심역량 진단 참여 안내(2학년/3학년/4학년 대상)"


@pytest.mark.parametrize(
    ("title", "grade", "on", "fit"),
    [
        (CHECKUP, 1, "2026-12-29", Fit.NO),
        (CHECKUP, 2, "2026-12-29", Fit.CHECK),
        (CHECKUP, 5, "2026-12-29", Fit.CHECK),  # 초과 학기는 모른다
        (CHECKUP, 0, "2026-12-29", Fit.CHECK),
        # 새 학년도이거나 해를 안 적었으면 겨울에는 새 학년일 수 있다
        (CHECKUP.replace("2026", "2027"), 1, "2026-12-29", Fit.CHECK),
        ("[전기과 3·4학년 대상] 제어 강의", 2, "2026-12-29", Fit.CHECK),
        ("제어 강의 [3·4학년 대상]", 1, "2026-10-01", Fit.NO),
        ("[전기과 3·4학년 대상] 제어 강의", 1, "2026-10-01", Fit.CHECK),
        ("교육봉사단 모집(중학교 1~3학년 대상)", 4, "2026-10-01", Fit.CHECK),
        ("중학생 학습 멘토 모집(1~3학년 대상)", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 지역아동센터 학습지도 봉사자 모집", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 교육기부 멘토 모집", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 방학 학습 멘토 모집", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 돌봄 멘토링 참여 대학생 모집", 4, "2026-10-01", Fit.CHECK),
        ("늘봄학교(1~2학년 대상) 강사 채용", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 겨울방학 돌봄 봉사 모집", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 온종일 돌봄 근로장학생 모집", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 코딩 멘토단 모집", 4, "2026-10-01", Fit.CHECK),
        ("방과후 교실(1~2학년 대상) 보조강사 구인", 4, "2026-10-01", Fit.CHECK),
        ("[1~2학년 대상] 방학 중 멘토링 봉사 모집", 4, "2026-10-01", Fit.CHECK),
        # 대학생이 받는 것이면 괄호의 학년은 우리 학교의 학년이다
        ("(1학년 대상) 신입생 멘토링 프로그램 참여 학생 모집", 3, "2026-10-01", Fit.NO),
        ("(2학년 대상) 전공 튜터링 참여자 모집", 3, "2026-10-01", Fit.NO),
        ("[1학년 대상] 사회봉사 교과목 수강 안내", 3, "2026-10-01", Fit.NO),
        ("교원 임용 설명회(4학년 대상) - 현직 교사 초청", 3, "2026-10-01", Fit.NO),
        ("[3~4학년 대상] 현직자 강사 초청 취업 특강", 1, "2026-10-01", Fit.NO),
        ("설명회(1학년 대상), 취업 특강(4학년 대상)", 3, "2026-10-01", Fit.CHECK),
        ("안내(휴학생 및 4학년 대상)", 2, "2026-10-01", Fit.CHECK),
        ("특강(1학년 대상 우선)", 2, "2026-10-01", Fit.CHECK),
        ("진단 안내(4학년 대상 제외)", 1, "2026-10-01", Fit.CHECK),
        ("특강(3.4학년 대상)", 3, "2026-10-01", Fit.CHECK),
        ("특강(2학년부터 4학년 대상)", 3, "2026-10-01", Fit.CHECK),
        # 다음 학기의 학년은 지금 학년이 아니다
        ("2026학년도 사전교육 신청(2027-1학기)(3학년 대상)", 2, "2026-12-29", Fit.CHECK),
        ("2026학년도 다음 학기 현장실습 신청(3학년 대상)", 2, "2026-12-29", Fit.CHECK),
        ("2026학년도 2학기 또래코칭 프로그램 (1, 2학년 대상 운영)", 3, "2026-12-29", Fit.NO),
        # 누구의 글인지 못 박은 말이 아니다
        ("2026학년도 4학년 에세이 보고서 평가 안내", 1, "2026-12-29", Fit.CHECK),
    ],
)
def test_a_title_that_names_the_grades_shuts_out_the_others(
    title: str, grade: int, on: str, fit: Fit
) -> None:
    who = student(grade=grade, grade_saved_on=on)
    assert _post("1", title).fit(who, date.fromisoformat(on)) is fit
    excused = EligibilityCriteria(conditions=(Condition("1학년도 가능", role=Role.EXCEPTION),))
    assert _post("1", title, eligibility=excused).fit(who, date.fromisoformat(on)) is Fit.CHECK


def test_the_body_wins_when_it_says_my_grade_can_apply() -> None:
    open_to_all = Condition(
        "전 학년", about=About.GRADE, values=("1", "2", "3", "4"), quote="1~4학년", is_sure=True
    )
    post = _post(
        "1", CHECKUP, "소프트웨어학부", eligibility=EligibilityCriteria(conditions=(open_to_all,))
    )
    assert post.fit(student(grade=1), date(2026, 12, 29)) is Fit.YES
    shut = _post("2", CHECKUP, "소프트웨어학부")
    assert shut.match(student(grade=1), date(2026, 12, 29)) == ("", "")
