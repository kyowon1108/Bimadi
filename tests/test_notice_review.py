"""관리자 의견함의 `다시 볼 공지`가 가이드에서 사라진 날짜를 알리는지."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from typing import cast

import pytest

from app.domain.notice import DeadlineKind, DeadlineSpec, Notice
from app.ports.repositories import NoticeRepository
from app.seed.guide import journeys
from app.services.notice_review import NoticeReview
from tests.fixtures import build_sample_notices

NOW = datetime(2026, 12, 28, 12)
RETURN = "2027학년도 1학기 복학 일정 및 절차 안내 공고"


def _reasons(title: str, *days: tuple[str, DeadlineKind, str]) -> list[str]:
    deadlines = tuple(DeadlineSpec(label, kind, end) for label, kind, end in days)
    base = build_sample_notices()[0]
    notice: Notice = replace(base, id="n1", title=title, apply_method="", deadlines=deadlines)
    repository = SimpleNamespace(
        revision=lambda: 1, list_cards=lambda: [notice], get_by_id=lambda _: notice
    )
    review = NoticeReview(cast(NoticeRepository, repository), lambda: NOW, journeys())
    return [r for item in review.items() for r in item["reasons"] if "가이드" in r]


@pytest.mark.parametrize("name", ["수강신청 기간(예정)", "복학생 등록금 납부(예정)"])
def test_a_day_written_only_as_a_plan_is_not_missing(name: str) -> None:
    applying = ("복학 신청", DeadlineKind.APPLY, "2027-02-26")
    reported = " ".join(_reasons(RETURN, applying, (name, DeadlineKind.EVENT, "2027-02-23")))
    place = "복학 수강신청" if "수강신청" in name else "복학 등록금 납부"
    assert place not in reported
    assert place in " ".join(_reasons(RETURN, applying))


def test_a_renamed_deadline_is_reported() -> None:
    odd = ("학교로 돌아오기", DeadlineKind.APPLY, "2027-02-26")
    assert any("복학 복학 신청" in r for r in _reasons(RETURN, odd))
