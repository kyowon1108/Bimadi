"""접수를 못 하게 되는 조건을 가려 요약에서 접지 않는다."""

from datetime import datetime

import pytest

from app.domain.blocking_duty import blocks_applying, closes_the_counter, is_told_by, repeats
from app.domain.eligibility import Detail, Duty, EligibilityCriteria, Slot
from app.domain.notice import DeadlineKind, DeadlineSpec
from tests.support.notices import make_notice

NOW = datetime(2026, 12, 29, 12)


@pytest.mark.parametrize(
    "text",
    [
        # 접수 시간에서 빠지는 때
        "접수 시간 중 점심시간(12:00~13:00) 제외",
        "접수 시간 10:00~16:00(점심 12:00~13:00)",
        "주말 및 공휴일에는 방문 접수 불가",
        "주말, 공휴일에는 접수 안 함",
        "접수중단 기간에 지원서 접수, 취소 등 누리집 사용 불가",
        # 접수 길의 제한
        "현장 접수만 가능",
        "우편, 이메일 제출 불가, 홈페이지로만 제출",
        "제출서류는 원본만 접수(팩스, 사본 불가)",
        "안내된 링크로만 열람, 지원 가능",
        "이메일, 팩스 제출은 받지 않음",
        "우편은 9월 6일까지 도착해야 인정",
        "접수 마감일 도착분만 인정",
        "대리 신청 불가",
        "지원자는 반드시 우편으로만 접수",
        "반드시 학생 본인이 직접 신청",
        # 신청 전에 다른 사람에게 받아야 하는 것
        "신청서에 지도교수 서명 또는 날인 필수",
        "원서에 지도교수 추천사유와 날인을 미리 받아야 함",
        "제출 전 소속 학과장 서명 받기",
        "추천서를 마감 전에 미리 받아야 함",
    ],
)
def test_what_stops_an_application_is_not_folded(text: str) -> None:
    assert blocks_applying(text)


@pytest.mark.parametrize(
    "text",
    [
        # 뽑힌 뒤의 일, 돌려받는 일, 환수
        "인증서 우편수령 불가",
        "주제 변경은 지도교수 승인 필요",
        "승인 없이 타 장학금을 받으면 취소",
        "제출 서류는 일체 반환 불가",
        "점심시간에는 수령 불가",
        "출국 전 교과목이수계획서에 지도교수 승인 필요",
        "허가 후 기한 내 등록금 미납 시 제적",
        # 일부 학생에게만 걸리는 일
        "외국인 학생은 인터넷 신청 불가(오프라인 제출만 가능)",
        "타과 지도교수 희망자는 학과장 서명을 미리 받기",
        "유급복학은 모두 방문 신청만",
        "복수전공 인정 시 해당 학과장 서명 필수",
        "산학연계 시 지도교수 허가 필수",
        "신청서에 보호자 서명 필요",
        # 길을 막는 말이 아니다
        "주말, 공휴일 포함 24시간 신청 가능(마감일 제외)",
        "공휴일은 실제출석일수 제외",
        "문의는 이메일로만 접수 가능",
        "마감 이후 이메일 제출 불가",
        "신청 전 전자서명 수단 준비 필요",
        "중복 지원 불가",
        "학교 추천을 받아도 최종 심사에서 탈락 가능",
    ],
)
def test_the_rest_stays_folded(text: str) -> None:
    assert not blocks_applying(text)


def test_the_source_tells_whose_rule_it_is() -> None:
    text = "인터넷 신청 불가, 방문 제출만 가능"
    assert blocks_applying(text, "인터넷 신청 불가(방문 제출만 가능)")
    assert not blocks_applying(text, "※ 외국인 학생은 인터넷 신청 불가(방문 제출만 가능)")


@pytest.mark.parametrize(
    ("method", "text", "has_button", "told"),
    [
        ("홈페이지 온라인 신청", "온라인 접수만 가능", True, True),
        ("서식 작성 → 교학팀 방문 접수", "방문 접수만 가능", False, True),
        # 단추가 있으면 방법은 접혀 있다
        ("서식 작성 → 교학팀 방문 접수", "방문 접수만 가능", True, False),
        ("교학팀 방문 접수", "방문 접수만 가능, 신청서에 지도교수 서명 필요", False, False),
        ("교학팀 방문 접수", "반드시 본인이 직접 방문 접수만 가능", False, False),
        # 방법의 `현장`은 증명서를 떼는 곳이다
        ("증명서 현장 발급 → 116호 접수", "현장 접수만 가능", False, False),
        ("교학팀 방문 접수", "방문 접수만 가능, 우편 불가", False, False),
        ("온라인 지원 → 이메일 제출", "이메일 제출 없이 온라인 지원만 하면 불합격", True, False),
        ("교학팀 방문 접수", "방문 접수만 가능(점심시간 제외)", False, False),
    ],
)
def test_what_the_method_already_says_is_not_repeated(
    method: str, text: str, has_button: bool, told: bool
) -> None:
    assert is_told_by(method, text, has_button=has_button) is told


@pytest.mark.parametrize(
    ("texts", "again"),
    [
        # 사람이 두 조건을 한 줄로 고쳐 넣은 뒤에도 전에 읽은 두 줄이 남아 있다
        (
            [
                "현장 접수만 가능, 점심시간(12:00~13:00) 제외",
                "현장 접수만 가능",
                "접수 시간 중 점심시간(12:00~13:00) 제외",
            ],
            {1, 2},
        ),
        (["현장 접수만 가능", "현장 접수만 가능"], {1}),
        (["이메일 접수 불가", "이메일 제출 불가, 홈페이지로만 제출"], {0}),
        # 한 낱말이라도 다르면 다른 조건이다
        (["이메일 접수만 가능", "이메일은 마감일 도착분만 인정"], set()),
        (["이메일 접수만 가능", "우편, 이메일 모두 접수 마감일 도착분만 인정"], set()),
        (["우편 접수만 가능, 이메일 불가", "우편 접수 불가"], set()),
        (["우편 접수만 가능", "우편 접수 불가"], set()),
        (["방문 접수만 가능, 우편 불가", "이메일, 우편 접수 불가"], set()),
        (["점심시간(12:00~13:00) 제외", "점심시간(11:30~13:00) 제외"], set()),
    ],
)
def test_one_condition_is_told_once(texts: list[str], again: set[int]) -> None:
    assert repeats(texts) == again


def test_a_corrected_line_leaves_no_repeat_in_the_detail() -> None:
    fixed = "현장 접수만 가능, 점심시간(12:00~13:00) 제외"
    old = ("미등록 시 제적", "현장 접수만 가능", "접수 시간 중 점심시간(12:00~13:00) 제외")
    duties = tuple(Duty(t) for t in (fixed, *old))
    notice = make_notice("n", "가온 모집", eligibility=EligibilityCriteria(duties=duties))
    shown = notice.to_detail_dict(NOW)["eligibility"]
    assert shown["duties"] == [fixed, "미등록 시 제적"]
    assert shown["blocking"] == [0]


@pytest.mark.parametrize(
    ("place", "closes"),
    [
        ("사무실 근무 10:00~16:00(점심 12:00~13:00 제외)", True),
        ("교학팀(207호) 방문 접수(점심시간 제외)", True),
        ("106호 방문 제출만(평일 9~17시, 주말, 공휴일 제외)", True),
        ("교학팀(207호) 방문 접수", False),
        ("문의 02-940-0000(평일 9~18시, 점심 12~13시 제외)", False),
        ("전자민원(평일 07:00~22:00, 주말 제외) 또는 방문예약", False),
    ],
)
def test_the_place_tells_when_it_is_closed(place: str, closes: bool) -> None:
    assert closes_the_counter(place) is closes


def _with_place(place: Detail, *duties: str, days: tuple[DeadlineSpec, ...]) -> dict:
    who = EligibilityCriteria(duties=tuple(map(Duty, duties)), details=(place,))
    shown = make_notice("n", "가온 모집", *days, eligibility=who).to_detail_dict(NOW)
    return shown["eligibility"]


def test_hours_written_only_at_the_place_are_raised_once() -> None:
    hours = "사무실 근무 10~16시(점심 12~13시 제외)"
    apply = (DeadlineSpec("서류 제출", DeadlineKind.DOCUMENT, "2027-01-19T15:30"),)
    place = Detail(hours, Slot.WHERE)
    shown = _with_place(place, "제출은 1차에 한함", days=apply)
    assert shown["duties"] == ["제출은 1차에 한함", hours]
    assert shown["blocking"] == [1]
    # 주의에 이미 있으면 되풀이하지 않는다
    told = _with_place(place, "점심시간 접수 제외", days=apply)
    assert (told["duties"], told["blocking"]) == (["점심시간 접수 제외"], [0])
    # 신청을 받지 않거나 한 갈래만의 접수처면 올리지 않는다
    assert _with_place(place, days=())["duties"] == []
    assert _with_place(Detail(hours, Slot.WHERE, "창업휴학"), days=apply)["duties"] == []


def test_the_detail_points_at_them_after_the_month_line() -> None:
    duties = tuple(Duty(t) for t in ("미등록 시 제적", "현장 접수만 가능", "발표는 2월"))
    month = DeadlineSpec("신청", DeadlineKind.APPLY, "2027-01-31", evidence_quote="2027년 1월 중")
    notice = make_notice("n", "가온 모집", month, eligibility=EligibilityCriteria(duties=duties))
    shown = notice.to_detail_dict(NOW)["eligibility"]
    assert shown["duties"][0] == "1월 중 신청 마감"
    assert [shown["duties"][i] for i in shown["blocking"]] == ["현장 접수만 가능"]
