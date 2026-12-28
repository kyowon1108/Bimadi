"""모든 시험이 함께 쓰는 fixture. 앱을 띄우는 시험은 `client`를 받는다.

더 줄 것이 있는 파일은 `settings`(환경 변수), `notices`(저장해 둘 공지), `browser`(TestClient에
줄 것)를 같은 이름으로 덮어쓴다. 그 밖의 준비는 `app`이나 `client`를 받아 덧붙인다.
"""

from __future__ import annotations

import functools
import gc
import sqlite3
import ssl
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.adapters.db.connection import SqliteManager
from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.notice import Notice
from app.services import campus_services
from tests.support.push import FakeSender
from tests.support.term import EVENTS, Clock

# 앱이 읽는 환경 변수. 돌리는 곳에 있는 값이 시험에 섞이지 않게 비운다
FROM_OUTSIDE = (
    "ADMIN_PORT",
    "ADMIN_TOKEN",
    "AI_DAILY_CALL_CAP",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
    "CRAWL_RELAY_CERT",
    "CRAWL_RELAY_TOKEN",
    "CRAWL_RELAY_URL",
    "HOMELAB_ENV",
    "HOMELAB_NAME",
    "HOMELAB_SHA",
    "HOMELAB_URL",
    "KAKAO_CLIENT_ID",
    "KAKAO_CLIENT_SECRET",
    "KAKAO_REDIRECT_URI",
    "KW_CAMPUS_DATA_URL",
    "OLD_PUBLIC_URLS",
    "PORT",
    "PUBLIC_BASE_URL",
    "SESSION_SECRET",
    "STATIC_DIR",
)


def pytest_collection_finish() -> None:
    """앱은 공지를 읽을 때마다 gc.collect를 부른다. 이미 읽어 둔 모듈까지 매번 훑지 않게 한다."""
    gc.collect()
    gc.freeze()


@pytest.fixture(scope="session", autouse=True)
def _one_set_of_certificates() -> Iterator[None]:
    """밖으로 나가지 않으니 앱마다 인증서 묶음을 새로 읽지 않는다."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ssl, "create_default_context", functools.cache(ssl.create_default_context))
        yield


@pytest.fixture(autouse=True)
def _quick_disk(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """전원이 나갈 일이 없으니 디스크에 닿기를 기다리지 않는다.

    앱은 물을 때마다 DB를 열고 닫는다. 하나를 열어 두어 닫을 때마다 WAL을 합치지 않게 한다.
    """
    opened, kept = SqliteManager._open_raw, {}

    def open_raw(self: SqliteManager) -> sqlite3.Connection:
        conn = opened(self)
        conn.execute("PRAGMA synchronous=OFF")
        if self.db_path not in kept:
            kept[self.db_path] = opened(self)
            kept[self.db_path].execute("SELECT 1 FROM sqlite_master").fetchone()
        return conn

    monkeypatch.setattr(SqliteManager, "_open_raw", open_raw)
    yield
    for conn in kept.values():
        conn.close()


@pytest.fixture(autouse=True)
def _own_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in FROM_OUTSIDE:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TESTING", "1")
    monkeypatch.setenv("SYNC_ENABLED", "false")


@pytest.fixture
def settings() -> dict[str, str]:
    return {}


@pytest.fixture
def notices() -> Sequence[Notice]:
    return ()


@pytest.fixture
def browser() -> dict[str, Any]:
    return {}


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: dict[str, str]) -> AppConfig:
    for name, value in {"DATA_DIR": str(tmp_path / "data"), **settings}.items():
        monkeypatch.setenv(name, value)
    return AppConfig.from_env()


@pytest.fixture
def app(config: AppConfig, notices: Sequence[Notice]) -> FastAPI:
    made = create_app(config)
    if notices:
        made.state.container.notice_repo.upsert_many(list(notices))
    return made


@pytest.fixture
def client(app: FastAPI, browser: dict[str, Any]) -> Iterator[TestClient]:
    with TestClient(app, **browser) as tc:
        yield tc


@pytest.fixture
def sender(client: TestClient) -> FakeSender:
    """휴대폰으로 보낸 알림이 `sender.sent`에 모인다."""
    fake = FakeSender()
    container = client.app.state.container  # type: ignore[attr-defined]
    container.reminders._sender = container.openings._sender = fake
    return fake


@pytest.fixture
def db(tmp_path: Path) -> SqliteManager:
    """앱 없이 저장소만 볼 때 쓰는 빈 DB."""
    manager = SqliteManager(tmp_path / "t.db")
    manager.initialize()
    return manager


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def term_client(
    app: FastAPI, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """`이번 학기 할 일`을 보는 앱. `clock.at`을 바꾸면 그때의 할 일이 보인다."""
    monkeypatch.setattr(campus_services, "_now_kst", clock)
    monkeypatch.setattr(app.state.container.term, "_now", clock)
    app.state.container.campus_repo.replace_calendar(2027, EVENTS)
    with TestClient(app) as tc:
        yield tc
