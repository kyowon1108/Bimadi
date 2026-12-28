"""AI가 옮긴 말이 원문과 적는 법만 다를 때 버리지 않는다. 실제로 버려졌던 줄로 확인한다."""

from __future__ import annotations

import pytest

from app.adapters.ai.condition_reader import ConditionReader


def _kept(text: str, quote: str) -> int:
    line = {"quote": quote, "source": "body", "text": text}
    answer = {"duties": [line], "details": [], "conditions": []}
    return len(ConditionReader(f"공지\n{quote}\n끝", False).read(answer).duties)


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        (
            "2.18.~2.23. 이후 복학생은 1일만 신청",
            "수강신청 기간(2. 18.~2. 23.) 이후 복학한 학생은 1일만 신청",
        ),
        ("타 분반은 2.23.에 신청", "다른 분반은 2. 23.(화)에 신청할 수 있습니다."),
        ("12.16. 상환처리 전까지 신청 불가", "2026. 12. 16.(수) 상환처리 전까지 신청 불가"),
        ("매주 화 9:40~12:40, 13:30~16:30", "매주 화요일 오전 9:40~12:40, 오후 1:30~4:30"),
        ("문의 진로센터(031-390-1427, 1464)", "진로센터 (031-390-1427,1464)"),
        (
            "지정된 전공 5과목 필수",
            "다섯 과목은 반드시 수강하고, 1~2과목을 더 듣는다.",
        ),
    ],
)
def test_same_fact_written_another_way_is_kept(text: str, quote: str) -> None:
    assert _kept(text, quote) == 1


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("2.19.에 신청", "다른 분반은 2. 23.(화)에 신청할 수 있습니다."),
        ("매주 화 14:30 시작", "매주 화요일 오후 1:30 시작"),
        (
            "지정된 전공 6과목 필수",
            "다섯 과목은 반드시 수강하고, 1~2과목을 더 듣는다.",
        ),
        # 오전과 오후, 과목과 사람, 날짜와 평점, 전화번호와 인원을 바꿔 적은 것
        ("21:30 출석", "오전 9:30 출석, 오후 2:00 귀가"),
        ("21:30 출석", "9:30 출석, 2:00 PM 귀가"),
        ("5명 선발", "다섯 과목 수강자 중 선발"),
        ("최저 평점은 3.5.", "3월 5일 발표, 최저 평점은 4.0"),
        ("최저 평점은 3.5. 미달은 탈락", "3월 5일 발표, 최저 평점은 4.0. 미달은 탈락"),
        ("1464명 선발", "선발 문의 031-390-1427,1464"),
        ("신청 2027년 3월 5일", "신청 March 5, 2025"),
        ("26.1학기 재학생", "’26.2학기 재학생"),
        ("12.17 오토랜드 견학", "2026년 12월 16일(수) 오토랜드 견학"),
        ("평점 2.18 이상", "2. 18.(목) 신청, 평점 3.0 이상"),
    ],
)
def test_different_fact_is_still_thrown_away(text: str, quote: str) -> None:
    assert _kept(text, quote) == 0


def test_a_mismatch_inside_the_notice_can_be_told() -> None:
    body = "공지\n일시: 11월 26일(화) 16:30 ~ 18:00\n포스터 안내: 18:30 종료\n끝"
    line = {"quote": "16:30 ~ 18:00", "source": "body"}

    def kept(text: str) -> int:
        answer = {"duties": [{**line, "text": text}], "details": [], "conditions": []}
        return len(ConditionReader(body, False).read(answer).duties)

    assert kept("끝나는 시각이 18:00과 18:30으로 달라 확인 필요") == 1
    assert kept("끝나는 시각이 18:00과 19:30으로 달라 확인 필요") == 0
    assert kept("정원이 50만원과 18명으로 달라 확인 필요") == 0
