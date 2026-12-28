"""`이번 학기 할 일`. 2026-12-28 오후 3시에 학사일정을 받아 둔 앱과 실제 공지의 날짜."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient

from app.domain.campus import AcademicEvent
from tests.support.notices import due, read_notice

NATIONAL = "tuition/national:2027-1"
FIRST, PAPERS = "1차 신청", "서류제출 및 가구원 동의"
EVENTS = [
    AcademicEvent("2027-02-01", "2027-02-26", "2027학년도 1학기 복학신청"),
    AcademicEvent("2027-02-15", "2027-02-26", "2027학년도 1학기 등록"),
    AcademicEvent("2027-02-18", "2027-02-23", "2027학년도 1학기 수강신청"),
    AcademicEvent("2027-08-17", "2027-08-27", "2학기 등록"),
]


class Clock:
    """`at`을 바꾸면 할 일을 고르는 때가 바뀐다."""

    def __init__(self) -> None:
        self.at = datetime(2026, 12, 28, 15)

    def __call__(self) -> datetime:
        return self.at


SCHOLARSHIP = read_notice(
    "53720",
    "2027학년도 1학기 국가장학금 1차 신청 안내",
    due(FIRST, "2027-01-07T18:00", "2026-11-24T09:00"),
    due(PAPERS, "2027-01-14T18:00", "2026-11-24T09:00", "document"),
)
ENROLL = read_notice(
    "53891",
    "2027학년도 1학기 수강신청 공고",
    due("2~4학년 신청", "2027-02-18T15:00", "2027-02-18T10:00"),
    due("1학년 수강신청", "2027-02-22T15:00", "2027-02-22T10:00"),
    due("전체·편입·재입학생 수강신청", "2027-02-23T15:00", "2027-02-23T10:00"),
    due("추가 수강신청(이후 복학·미신청자)", "2027-02-26T15:00", "2027-02-24T10:00"),
    due("전체 재학생 수강정정", "2027-03-08T17:00", "2027-03-02T10:00"),
    due("수강포기 신청", "2027-03-22T17:00", "2027-03-16T09:00"),
)
CONTEST = read_notice(
    "c1",
    "캠퍼스 사진 공모전",
    due("신청", "2027-01-20T18:00"),
    due("작품 제출", "2027-01-25T18:00", kind="document"),
)


def view(client: TestClient) -> dict[str, Any]:
    return client.get("/api/v1/term").json()


def mark(client: TestClient, key: str, step: str, done: bool = True, **more: str):
    sent = {"key": key, "step": step, "done": done, **more}
    return client.put("/api/v1/term/steps", json=sent)


def task(view: dict[str, Any], key: str) -> dict[str, Any]:
    return next(t for g in ("now", "waiting", "finished") for t in view[g] if t["key"] == key)


def now_step(task: dict[str, Any]) -> str:
    return task["steps"][task["current"]]["title"] if task["current"] >= 0 else ""
