"""학생과 손님. 가입, 로그인, 찜과 등록."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.domain.notice import Notice
from app.domain.student import StudentProfile
from app.domain.terms import TERMS_VERSION

QUICK_START = "/api/v1/auth/quick-start"


def student(**changes: object) -> StudentProfile:
    mine = {
        "id": "s",
        "college": "인공지능융합대학",
        "department": "소프트웨어학부",
        "grade": 2,
        "enrollment": "enrolled",
    }
    return StudentProfile(**(mine | changes))  # type: ignore[arg-type]


def visit(client: TestClient) -> str:
    """학과를 고르지 않은 손님으로 들어온다."""
    client.post(QUICK_START, json={"nickname": "광운 학우"})
    return me(client)["id"]


def join(
    client: TestClient,
    grade: int = 3,
    enrollment: str = "enrolled",
    department: str = "화학공학과",
) -> None:
    profile = {"nickname": "", "department": department, "enrollment": enrollment}
    sent = {**profile, "grade": grade, "agreed_terms": TERMS_VERSION}
    assert client.post(QUICK_START, json=sent).status_code == 200


def believe_kakao(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """카카오에 묻지 않고, 코드 `아이디:이름`을 그 사람으로 본다."""
    monkeypatch.setattr(
        app.state.container.kakao,
        "exchange_code_and_fetch_profile",
        lambda code, _uri: tuple(code.split(":")),
    )


def log_in(client: TestClient, code: str, next_path: str = "/") -> str:
    """카카오로 로그인하고, 그 뒤에 갈 주소를 준다."""
    start = client.get("/api/v1/auth/kakao/login", params={"next": next_path})
    state = start.headers["location"].split("state=")[1].split("&")[0]
    back = client.get("/api/v1/auth/kakao/callback", params={"code": code, "state": state})
    dest = back.headers["location"]
    if dest.endswith("?kakao=terms"):  # 처음 온 사람은 약관에 동의해야 가입된다
        client.post("/api/v1/auth/kakao/join", json={"agreed_terms": TERMS_VERSION})
    return dest.removesuffix("?kakao=terms")


def me(client: TestClient) -> dict | None:
    return client.get("/api/v1/me").json()["student"]


def count_people(app: FastAPI) -> int:
    with app.state.container.db.connection() as conn:
        return conn.execute("SELECT count(*) FROM students").fetchone()[0]


def bookmark(client: TestClient, notice_id: str, **more: object) -> None:
    """찜만 한다."""
    sent = {"notice_id": notice_id, **more}
    assert client.post("/api/v1/bookmarks", json=sent).status_code == 200


def save(client: TestClient, notice_id: str, **more: str) -> None:
    """찜하고 일정에 등록한다. 마감을 적지 않으면 카드에 보이는 대표 마감이다."""
    first = client.get(f"/api/v1/notices/{notice_id}").json()["primary_deadline"]
    if not more and first:
        more = {"deadline_label": first["label"], "ends_at": first["ends_at"]}
    bookmark(client, notice_id, **more)


def register(client: TestClient, notice: Notice, *names: str) -> None:
    """고른 마감들로 바꾼다."""
    picks = [{"label": d.label, "ends_at": d.ends_at} for d in notice.deadlines if d.label in names]
    bookmark(client, notice.id, deadlines=picks)


def saved_ids(client: TestClient) -> set[str]:
    return {b["notice_id"] for b in client.get("/api/v1/bookmarks").json()["items"]}
