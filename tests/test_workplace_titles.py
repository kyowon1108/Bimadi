"""국가근로의 신청과 근로지 신청은 제목의 말이 조금 달라도 섞이지 않는다."""

import pytest
from test_guide import _apply, _find, _hero, _notice, _step


@pytest.mark.parametrize(
    "word", ["희망근로기관(근로지)", "희망 근로기관", "희망근로지", "희망 근로지"]
)
def test_workplace_title_preserves_stage(word: str) -> None:
    notice = _notice(
        f"국가근로장학금(사업) 신청자 대상 {word} 신청 안내",
        _apply("신청", "2027-02-04", "2027-02-10"),
    )
    main = _find(_hero("earn/work"), notice)
    follow = _find(_step("earn/work", "근로지 신청"), notice)
    assert (main and main.ends_at, follow and follow.ends_at) == (None, "2027-02-10")


def test_region_in_main_title_does_not_turn_it_into_workplace_selection() -> None:
    notice = _notice(
        "국가근로장학금 신청 안내 (희망근로지역 기재)",
        _apply("신청", "2027-02-04", "2027-02-10"),
    )
    assert _find(_hero("earn/work"), notice) is not None
    assert _find(_step("earn/work", "근로지 신청"), notice) is None
