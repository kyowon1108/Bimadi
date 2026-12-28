"""달력의 공휴일. 음력 명절과 대체휴일이 실제 달력과 같아야 한다."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.calendar.korean_holidays import KoreanHolidays
from app.api.app_factory import create_app
from app.config import AppConfig


def test_new_year_by_the_moon_and_its_substitute_day() -> None:
    found = KoreanHolidays().between(date(2027, 2, 1), date(2027, 3, 1))
    assert [(h.day.isoformat(), h.name) for h in found] == [
        ("2027-02-06", "설 연휴"),
        ("2027-02-07", "설날"),
        ("2027-02-08", "설 연휴"),
        ("2027-02-09", "대체휴일"),
        ("2027-03-01", "삼일절"),
    ]


def test_names_fit_one_cell_of_a_phone_calendar() -> None:
    names = {h.name for h in KoreanHolidays().between(date(2024, 1, 1), date(2030, 12, 31))}
    assert {name for name in names if "휴일" in name} <= {"대체휴일", "임시공휴일"}
    alone = {name for name in names if "·" not in name and "선거" not in name}
    assert max(len(name.replace(" ", "")) for name in alone) <= 7, alone


def test_two_holidays_on_one_day_are_both_named() -> None:
    def name_of(day: date) -> str:
        return KoreanHolidays().between(day, day)[0].name

    assert set(name_of(date(2025, 5, 5)).split("·")) == {"어린이날", "부처님오신날"}
    assert name_of(date(2028, 10, 3)) == "추석·개천절"


def test_the_calendar_carries_holidays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SYNC_ENABLED", "false")
    with TestClient(create_app(AppConfig.from_env())) as client:
        holidays = client.get("/api/v1/calendar").json()["holidays"]
    assert holidays == sorted(holidays, key=lambda h: h["date"])
    assert {"성탄절", "설날", "추석", "삼일절"} <= {h["name"] for h in holidays}
