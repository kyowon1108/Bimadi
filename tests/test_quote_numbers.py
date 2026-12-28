from __future__ import annotations

import pytest

from app.adapters.ai.grounding import numbers_come_from
from app.adapters.ai.quote_numbers import agrees_with_quote, as_written_in


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("팀은 2명 이상 4명 이하", "팀원은 2~4명으로 구성"),
        ("3명 미만이면 폐강", "정원 3~5명, 미달 시 폐강"),
        ("만 19세부터 34세까지만", "만 19~34세만 참여"),
        ("3월 8일 지나면 변경 불가", "변경 기간 3월 2일~8일, 이후 불가"),
        ("1.15까지 안 내면 취소", "서류 제출: 2027. 1. 4. ~ 15. 미제출 시 취소"),
        ("3점 미만이면 탈락", "평점 3.0점 미만 탈락"),
        ("평점 3.5(4.5 만점) 미달이면 취소", "2027. 1. 15. 기준 평점 3.5/4.5 미만은 취소"),
        ("오후 3시까지 방문", "09:00~15:00 방문 접수"),
        ("평일 9~18시만", "운영시간 평일 9시~18시"),
        ("1회차는 필수", "1, 2회 모두 참여"),
        ("100만원부터", "100만~600만원 지급"),
        ("9시 30분 전 입실", "09:30까지 입실"),
        ("정원 240명", "‘26.12.22~’27.2.26 240명 집체"),
        ("교육 2시간 필수", "오전 10시부터 2시간 교육"),
        ("서류는 직접 제출", "수강료 20만원"),
        ("1.18(월)까지 제출", "제출: 2027. 1. 18.(월)"),
        ("보증금 5만원", "보증금 50,000원, 수료 시 상금 30만원"),
        ("보증금 50,000원", "보증금 5만원, 상금 300,000원"),
        ("상금 1억 5천만원", "총상금 150,000,000원(대상 5,000만 원)"),
        ("교통비 5만 5천원", "교통비 55,000원, 숙박비 10만원"),
        ("3천원부터", "이용료 3천~5천원"),
        ("오전 9시 30분까지", "오전 9시 반까지 입실"),
        ("9시 반까지", "09:30까지 입실"),
    ],
)
def test_the_same_number_written_another_way_agrees(text: str, quote: str) -> None:
    assert agrees_with_quote(text, quote)


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("수강료 30만원", "수강료 20만원"),
        ("2회 이상 결석하면 수료 불가", "3회 이상 결석하면 수료 불가"),
        ("중도 포기 시 80% 반환", "중도 포기 시 50% 반환"),
        ("2.5까지 방문 제출", "2. 3.까지 방문 제출"),
        ("2월 5일까지 제출", "2월 3일까지 제출"),
        ("팀은 5명까지", "팀원은 2~4명으로 구성"),
        ("15시까지 방문 접수", "09:00~12:00 방문 접수"),
        ("1.19(화)까지 제출", "제출: 2027. 1. 18.(월)"),
        ("보증금 5만원", "보증금 500,000원"),
        ("보증금 30만원", "보증금 50,000원, 상금 3만원"),
        ("이용료 3만원부터", "이용료 3천~5천원"),
        ("9시까지", "오전 9시 반까지 입실"),
        ("9시 30분까지", "9시 반드시 입실"),
    ],
)
def test_a_number_from_another_line_does_not(text: str, quote: str) -> None:
    assert not agrees_with_quote(text, quote)


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("보증금 50,000원", "보증금 5만원"),
        ("보증금 5만원, 3명", "50,000원씩 3명"),
        ("13:30까지", "오후 1시 반까지"),
        ("9시 30분까지", "9시 반까지"),
    ],
)
def test_the_same_value_leaves_no_number_to_look_for(text: str, quote: str) -> None:
    assert numbers_come_from(as_written_in(quote, text), quote)


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("보증금 500,000원", "보증금 5만원"),
        ("보증금 5만원, 5명", "50,000원씩 3명"),
        ("14:30까지", "오후 1시 반까지"),
    ],
)
def test_another_value_stays_to_be_looked_for(text: str, quote: str) -> None:
    assert not numbers_come_from(as_written_in(quote, text), quote)
