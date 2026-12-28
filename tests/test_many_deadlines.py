"""공지 하나에서 마감을 여러 개 일정에 넣는다."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.notice import DeadlineKind, DeadlineSpec
from tests.support.notices import store_one as _notice
from tests.support.people import visit as _join
from tests.support.push import FakeSender, device_body as _body, remind_at as _at

pytestmark = pytest.mark.today("2026-12-28")

APPLY = {"label": "신청 마감", "ends_at": "2027-01-07T18:00"}
PAPERS = {"label": "서류제출", "ends_at": "2027-01-14T18:00"}


def _stock(client: TestClient) -> None:
    _notice(client, "many", "국가 어쩌고 장학생 모집", APPLY["ends_at"])
    repo = client.app.state.container.notice_repo  # type: ignore[attr-defined]
    both = (
        DeadlineSpec(APPLY["label"], DeadlineKind.APPLY, APPLY["ends_at"]),
        DeadlineSpec(PAPERS["label"], DeadlineKind.DOCUMENT, PAPERS["ends_at"]),
    )
    repo.upsert_many([replace(repo.get_by_id("many"), deadlines=both)])


def _pick(client: TestClient, *picks: dict[str, str]) -> dict[str, object]:
    res = client.post("/api/v1/bookmarks", json={"notice_id": "many", "deadlines": list(picks)})
    assert res.status_code == 200, res.text
    return client.get("/api/v1/bookmarks").json()["items"][0]


def _names(item: dict[str, object]) -> list[tuple[str, str]]:
    return [(d["label"], d["state"]) for d in item["deadlines"]]  # type: ignore[index]


def test_every_picked_deadline_goes_to_the_schedule(client: TestClient) -> None:
    _stock(client)
    _join(client)
    item = _pick(client, PAPERS, APPLY)
    assert _names(item) == [("신청 마감", "open"), ("서류제출", "open")]
    assert item["selected_ends_at"] == APPLY["ends_at"]  # 다음에 할 것
    ends = [d["ends_at"] for d in client.get("/api/v1/calendar").json()["saved_deadlines"]]
    assert ends == [APPLY["ends_at"], PAPERS["ends_at"]]
    ics = client.get("/api/v1/calendar.ics").text
    assert "UID:many-20270107" in ics and "UID:many-20270114" in ics
    assert _names(_pick(client, PAPERS)) == [("서류제출", "open")]  # 하나를 뺐다


def test_papers_are_still_due_after_applying(client: TestClient) -> None:
    _stock(client)
    _join(client)
    _pick(client, APPLY, PAPERS)
    client.put("/api/v1/bookmarks/many/applied", json={"applied": True})
    item = client.get("/api/v1/bookmarks").json()["items"][0]
    assert item["state"] == "open"  # 서류가 남았다
    assert _names(item) == [("신청 마감", "applied"), ("서류제출", "open")]


def test_picking_one_more_keeps_the_applied_mark(client: TestClient) -> None:
    _stock(client)
    _join(client)
    _pick(client, PAPERS)
    client.put("/api/v1/bookmarks/many/applied", json={"applied": True})
    assert _pick(client, APPLY, PAPERS)["applied_at"]


def test_each_deadline_is_reminded(
    client: TestClient, sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stock(client)
    _join(client)
    _pick(client, APPLY, PAPERS)
    app = client.app.state.container  # type: ignore[attr-defined]
    with app.db.connection() as conn:  # 오늘 찜한 것은 알리지 않는다
        conn.execute("UPDATE bookmarks SET created_at='2026-12-20T00:00:00+00:00'")
    assert client.put("/api/v1/push/subscription", json=_body()).json() == {"on": True}
    sent = [_at(client, monkeypatch, f"2027-01-{day:02d}T10:00") for day in (4, 6, 11, 13)]
    assert sent == [1, 1, 1, 1]


def test_an_old_database_gets_the_new_column(tmp_path: Path) -> None:
    from app.adapters.db.connection import SqliteManager

    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE bookmarks (student_id TEXT, notice_id TEXT, selected_deadline_label TEXT,"
            " selected_ends_at TEXT, memo TEXT, created_at TEXT, applied_at TEXT,"
            " PRIMARY KEY (student_id, notice_id))"
        )
        db.execute("INSERT INTO bookmarks VALUES ('a','n','신청','2027-01-07','','','')")
    SqliteManager(path).initialize()
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT more_json FROM bookmarks").fetchone() == ("[]",)
