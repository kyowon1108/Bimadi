"""시험이 보는 시계. 앱을 고치지 않고 파이썬의 시계만 돌린다. pyproject.toml이 맨 먼저 부른다.

`TEST_TODAY=2027-03-05`면 모든 시험이 그날에 돈다. `@pytest.mark.today("2026-12-28")`을 단 시험은
언제 돌려도 그날이다. 시각은 한국 시각이고 적지 않으면 낮 12시다. 돌린 뒤에도 시계는 똑같이 흐른다.
"""

from __future__ import annotations

import ctypes
import gc
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone, tzinfo

import pytest

_KST = timezone(timedelta(hours=9))
_real_utime = os.utime
# 컴퓨터의 시계는 맞추느라 몇 초씩 뒤로 가기도 한다. 처음 한 번만 보고 그 뒤로 흐른 만큼 더한다
_steady = time.monotonic
_began = time.time() - _steady()
_ahead = 0.0  # 진짜 시계보다 몇 초 앞서 있나


def _time() -> float:
    return _began + _steady() + _ahead


def _now(cls: type[datetime], tz: tzinfo | None = None) -> datetime:
    return cls.fromtimestamp(_time(), tz)


def _utcnow(cls: type[datetime]) -> datetime:
    return cls.fromtimestamp(_time(), UTC).replace(tzinfo=None)


def _utime(path, times=None, **how) -> None:
    """때를 주지 않으면 지금으로 적는다. 파일의 때도 같은 시계를 본다."""
    if times is None and "ns" not in how:
        times = (_time(), _time())
    _real_utime(path, times, **how)


def _turn_to(moment: str) -> None:
    global _ahead
    there = datetime.fromisoformat(moment if "T" in moment else f"{moment}T12:00")
    _ahead = there.replace(tzinfo=_KST).timestamp() - _began - _steady()


@contextmanager
def set_to(moment: str) -> Iterator[None]:
    global _ahead
    before = _ahead
    _turn_to(moment)
    try:
        yield
    finally:
        _ahead = before


# 앱이 `time.time`을 기본값으로 붙잡기 전에 바꾼다. `date.today()`도 `time.time`을 부른다
time.time, os.utime = _time, _utime
# C로 된 형이라 `datetime.now = ...`는 막혀 있다. 안의 표를 고치면 형이 그대로라 pydantic도 돈다
gc.get_referents(datetime.__dict__)[0].update(now=classmethod(_now), utcnow=classmethod(_utcnow))
ctypes.pythonapi.PyType_Modified(ctypes.py_object(datetime))
if os.environ.get("TEST_TODAY"):
    _turn_to(os.environ["TEST_TODAY"])


def pytest_report_header() -> str:
    return f"시계: {datetime.now(_KST):%Y-%m-%d %H:%M}"


@pytest.fixture(autouse=True)
def _on_the_marked_day(request: pytest.FixtureRequest) -> Iterator[None]:
    marked = request.node.get_closest_marker("today")
    if marked is None:
        yield
        return
    with set_to(*marked.args):
        yield
