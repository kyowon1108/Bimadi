"""학생 목록에 교직원만의 공지가 섞이지 않는지. 제목은 모두 실제 공지에서 가져왔다."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.domain.eligibility import Condition, EligibilityCriteria, Role
from app.domain.notice import Notice
from app.domain.notice_audience import is_for_most_students
from tests.fixtures import build_sample_notices


def _notice(title: str, *conditions: Condition, board: str = "kw-notice") -> Notice:
    base = build_sample_notices()[0]
    who = EligibilityCriteria(conditions=conditions)
    return replace(base, source_board=board, title=title, eligibility=who)


@pytest.mark.parametrize(
    "title",
    [
        "[1-2월] '인공지능, 에듀테크 활용 교육' 외부 연수 참여 교원 모집",
        "기간제 계약직원 모집 공고(총무처 재무팀 1명)",
        "2022학년도 후반기 겸임교수 모집 공고(2차)",
        "2022학년도 2학기 제2차 강사 채용 공고",
        "2026년 8월 말 퇴직교원 정부포상 추천 대상자 공개 검증",
        "신임교원 맞춤 프로그램",
        "[교원 대상] 2026학년도 교재(교안) 개발비 지원 신청 안내",
    ],
)
def test_posts_for_staff_leave_the_student_lists(title: str) -> None:
    assert not is_for_most_students(_notice(title))


@pytest.mark.parametrize(
    "title",
    [
        "제12기 국립외교원 국민외교아카데미 대학생 외교 연수 과정 참가자 모집",
        "2026년 청소년 교육 대학생 강사 모집",
        "2026학년도 2학기 교원자격 무시험검정 신청 안내",
        "2027-2028 풀브라이트 한국어 보조강사 프로그램 안내",
        "2027학년도 1학기 대학 교직원 직계자녀 장학금 신청 안내",
        "광운대학교 교직원 사칭 구매·계약 사기 피해 예방 안내",
        "2027학년도 1학기 캡스톤종합설계1 안내",
        "2026 문화 콘텐츠 전문가 초빙 특강 안내",
        "[교원] 2027 상반기 인턴 모집",
        "예비 교원 역량강화 캠프",
    ],
)
def test_posts_students_can_use_stay(title: str) -> None:
    assert is_for_most_students(_notice(title))


@pytest.mark.parametrize(
    "title",
    [
        "[취업] [NEOPHARM] 정규직 전환형 인턴직 채용 - 콘텐츠 마케터",
        "[취업] 2026년 서울문화재단 제3차 직원(기간제계약직) 공개채용 공고(~12/7)",
        "[IBK기업은행] 26년 하반기 일반직원(정규직) 수시채용",
        "[취업] 한국보건산업진흥원 계약직원 채용 안내",
    ],
)
def test_jobs_outside_the_school_reach_students(title: str) -> None:
    assert is_for_most_students(_notice(title, board="dept-biz"))


@pytest.mark.parametrize(
    "title",
    [
        "로봇특성화대학사업단 직원 채용공고",
        "정책법학대학 자산관리학과 행정조교 채용",
        "산학협력단 직원 채용 공고",
    ],
)
def test_the_schools_own_jobs_are_left_out_on_any_board(title: str) -> None:
    assert not is_for_most_students(_notice(title, board="dept-law"))


def test_the_conditions_tell_when_the_title_does_not() -> None:
    staff = Condition("2026-2학기 개설 교과목 적용 교내 전임교원")
    title = "AI 기반 실시간 번역시스템 적용 수업개발 지원"
    assert not is_for_most_students(_notice(title, staff))
    both = Condition("재학생 또는 전임교원")
    assert is_for_most_students(_notice(title, both))
    team = (Condition("국내 대학생 또는 대학원생"), Condition("소속 교원 1인 추천"))
    assert is_for_most_students(_notice("자율주행 챌린지", *team))
    for said in (
        "전임교원만 대상(학생 해당 없음)",
        "교원 대상(학생 불가)",
        "교원만, 학생 신청 불가",
    ):
        assert not is_for_most_students(_notice("AI 수업 활용 사례 공모", Condition(said)))
    advised = (Condition("평점 3.5 이상"), Condition("교원 추천을 받은 자"))
    assert is_for_most_students(_notice("우수 연구생 선발", *advised))
    left_out = Condition("전임교원 제외", role=Role.EXCLUDE)
    assert is_for_most_students(_notice(title, left_out))


@pytest.mark.parametrize(
    "title",
    [
        "2026년도 일본정부(문부과학성) 초청 일한공동 고등교육 유학생 교류사업(학부 1년 코스)"
        " 장학생 선발 안내",
        "2027 일본 정부 장학금 연구유학생 및 일한공동고등교육 유학생 교류사업 선발",
        "2025년도 국비유학생 및 국비연수생 선발 공고 안내",
        "2024년 화성시인재육성재단 해외유학생 및 교환학생 장학금 선발 안내",
        "대외국제처 산하 유학생 멘토단 KIF 8기 신입 회원 모집",
        "『외국인 유학생을 위한 한국어 튜터(한국인 학부 재학생)』모집 안내",
        "『외국인 유학생을 위한 한국어 튜터』 모집 안내",
        "2025학년도 2학기 어울림:멘토링 한국학생 & 외국 유학생 신청 추가 모집",
        "2026년 외국인 관광객 대상 통역가이드 봉사단 유스굿윌가이드 16기 단원 모집 안내",
        "2023 KAIAS 외국인 친구와 함께하는 스키 수업 신청 안내",
        "[박람회] 외국인투자기업(외국계) 채용박람회 안내",
        "외국인 유학생 한국어 도우미 모집",
        "유학생 버디 매칭 프로그램 참가자 모집",
        "유학생 버디 매칭 신청 안내",
        "외국인 유학생 멘토 모집 및 참여 유학생 모집",
        "국비유학생 선발 설명회(국비유학생 대상)",
        "해외유학생 장학금 신청 안내(해외유학생 대상)",
        "외국인 유학생 교류 캠프 참가자 모집(한국인 학생 별도 신청)",
        "유학생 버디 매칭 신청 안내(한국 학생 모집)",
        "2023 서울방문 외국인투어가이드 청소년봉사단 유스굿윌가이드 모집",
    ],
)
def test_titles_that_call_korean_students_stay(title: str) -> None:
    assert is_for_most_students(_notice(title))
    about = Condition("외국인 유학생에게 한국어를 가르치는 데 관심 있는 학생")
    assert is_for_most_students(_notice(title, about))


@pytest.mark.parametrize(
    "title",
    [
        "『유학생을 위한 한국어 튜터링』 참가자(외국인) 모집 안내(2023. 1학기)",
        "2024-1학기 광운앤아이 유학생 프로그램 외국인 튜터 모집 안내",
        "동일 국적 유학생 튜터링 프로그램 지원 안내 (~11/5 까지)",
        "외국인 유학생 대상 참빛 사랑 멘토링 안내",
        "KIF(대외국제처 산하 유학생 멘토단)와 함께하는 유학생 서울 나들이",
        "2025년 My5k 유학생 서포터즈 모집",
        "서울형 외국인 유학생 글로벌 바로봉사단 모집 안내",
        "외국인 유학생 채용박람회 안내(한국인 불가)",
        "외국인 유학생 채용박람회(한국인 학생은 참가할 수 없음)",
        "유학생 교류의 밤 참가자 모집",
        "외국인 유학생을 위한 멘토 매칭 신청 안내",
        "유학생 버디 프로그램 참가 유학생 모집",
        "유학생 도우미 배정 신청 안내(신입 유학생 대상)",
        "외국인 연구유학생(D-2-5) 체류자격 변경 안내",
        "유학생과 함께하는 김장 체험(외국인 유학생 대상)",
        "외국인 유학생 대상 한국어 튜터 신청 안내",
        "2027학년도 1학기 외국인 유학생 수강신청 공고",
    ],
)
def test_titles_that_call_only_foreigners_stay_hidden(title: str) -> None:
    assert not is_for_most_students(_notice(title))


def test_the_body_can_open_a_title_about_foreigners() -> None:
    title = "외국인 유학생 프로그램 운영진 모집"
    assert not is_for_most_students(_notice(title, Condition("학부 재학생")))
    both = Condition("외국인·내국인 모두 지원 가능", role=Role.EXCEPTION)
    assert is_for_most_students(_notice(title, Condition("학부 재학생"), both))
    helps = Condition("유학생에게 한국어를 가르칠 수 있는 재학생")
    assert is_for_most_students(_notice(title, helps))
    shut = Condition("한국인 학생 제외", role=Role.EXCLUDE)
    assert not is_for_most_students(_notice(title, shut))


@pytest.mark.parametrize(
    "text",
    [
        "대한민국 국적을 보유하지 않은 외국인 유학생",
        "대한민국 국적이 없는 자",
        "내국인 학생은 신청할 수 없음",
        "대한민국 국적자는 신청 대상이 아님",
        "한국인 배우자를 둔 외국인",
        "한국인 구직자는 별도 박람회",
        "한국인과 의사소통이 가능한 외국인 유학생",
    ],
)
def test_a_condition_that_shuts_koreans_out_does_not_open_the_post(text: str) -> None:
    title = "2026학년도 2학기 K 컬쳐 프로그램 외국인 유학생 모집"
    assert not is_for_most_students(_notice(title, Condition(text)))
