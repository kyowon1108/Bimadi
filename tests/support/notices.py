"""공지와 마감 만들기."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from app.domain.notice import DeadlineKind, DeadlineSpec, Notice, NoticePurpose
from tests.fixtures import build_sample_notices


def due(
    label: str, ends_at: str, starts_at: str | None = None, kind: str = "apply", quote: str = ""
) -> DeadlineSpec:
    return DeadlineSpec(label, DeadlineKind(kind), ends_at, starts_at, evidence_quote=quote)


def make_notice(notice_id: str, title: str = "", *deadlines: DeadlineSpec, **more) -> Notice:
    """꼭 있어야 하는 칸만 채운 공지. 시험이 보는 칸은 `more`에 적는다."""
    posted = more.get("posted_at", "2026-12-20")
    usual = {
        "source_board": "kw-notice",
        "board_label": "학사",
        "department": "학생복지팀",
        "college": "",
        "title": title or f"공지 {notice_id}",
        "summary": "",
        "body_text": "",
        "source_url": f"https://www.kw.ac.kr/{notice_id}",
        "posted_at": posted,
        "updated_at": posted,
        "purpose": NoticePurpose.ACADEMIC,
        "deadlines": deadlines,
    }
    return Notice(id=notice_id, **(usual | more))


def read_notice(
    uid: str, title: str, *deadlines: DeadlineSpec, posted: str = "2026-12-01", **more
) -> Notice:
    """AI가 본문까지 읽은 공지."""
    usual = {
        "body_text": "본문",
        "posted_at": posted,
        "purpose": NoticePurpose.MONEY,
        "analysis_source": "anthropic",
        "detail_fetched": True,
    }
    return make_notice(uid, title, *deadlines, **(usual | more))


def store(client: TestClient, *notices: Notice) -> None:
    client.app.state.container.notice_repo.upsert_many(list(notices))  # type: ignore[attr-defined]


def store_one(client: TestClient, uid: str, title: str, ends_at: str, **more) -> None:
    """예시 공지에서 제목과 마감만 바꿔 저장한다. 빈 마감이면 마감이 없는 공지다."""
    kind = more.pop("kind", DeadlineKind.APPLY)
    changes = {
        "id": uid,
        "title": title,
        "source_url": f"https://www.kw.ac.kr/{uid}",
        "is_sample": False,
        "deadlines": (due("신청", ends_at, kind=kind),) if ends_at else (),
    }
    store(client, replace(build_sample_notices()[0], **(changes | more)))
