"""관리자 화면은 따로 연 포트로만 들어온다. 공개 포트에서는 토큰이 맞아도 없는 주소다."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.app_factory import create_app
from app.config import ADMIN_PORT, CLOSED_PORT, AppConfig
from tests.support.pages import write_pages

TOKEN = "t" * 40


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def doors(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, str]]:
    """실제 서버를 두 포트로 띄운다. 어느 소켓으로 왔는지는 진짜 서버에서만 알 수 있다."""
    public, admin = _free_port(), _free_port()
    static = write_pages(tmp_path_factory.mktemp("static"), html="<head></head>home")
    write_pages(static / "admin", html="<head></head>dashboard")
    env = os.environ | {
        "PORT": str(public),
        "ADMIN_PORT": str(admin),
        "ADMIN_TOKEN": TOKEN,
        "DATA_DIR": str(tmp_path_factory.mktemp("data")),
        "STATIC_DIR": str(static),
        "SYNC_ENABLED": "false",
        "TESTING": "1",
    }
    server = subprocess.Popen([sys.executable, "-m", "app"], env=env, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{public}/healthz", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        yield f"http://127.0.0.1:{public}", f"http://127.0.0.1:{admin}"
    finally:
        server.terminate()
        server.wait(10)


PATHS = ("/admin", "/admin/", "/admin/index.html", "/api/v1/admin/reports", "/api/v1/admin/sync")


def test_the_public_door_hides_the_admin_page(doors: tuple[str, str]) -> None:
    public, _ = doors
    forged = {
        "X-Admin-Token": TOKEN,
        "Host": "127.0.0.1:8090",
        "X-Forwarded-Host": "127.0.0.1:8090",
        "X-Forwarded-Port": "8090",
        "Tailscale-User-Login": "owner@example.com",
    }
    for path in PATHS:
        assert httpx.get(public + path, headers=forged).status_code == 404, path
    sent = httpx.post(f"{public}/api/v1/admin/session", json={"token": TOKEN}, headers=forged)
    assert sent.status_code == 404
    for sneaky in ("/x/..%2fadmin/index.html", "//admin/", "/%61dmin/"):
        assert "dashboard" not in httpx.get(public + sneaky).text, sneaky
    assert httpx.get(f"{public}/").status_code == 200


def test_the_private_door_opens_it_with_the_token(doors: tuple[str, str]) -> None:
    _, private = doors
    assert "dashboard" in httpx.get(f"{private}/admin/").text
    assert httpx.get(f"{private}/healthz").text == "ok\n"
    ok = httpx.get(f"{private}/api/v1/admin/reports", headers={"X-Admin-Token": TOKEN})
    assert ok.status_code == 200
    wrong = httpx.get(f"{private}/api/v1/admin/reports", headers={"X-Admin-Token": "no"})
    assert wrong.status_code in (401, 404)


def test_the_private_door_shows_the_dashboard_without_a_token(doors: tuple[str, str]) -> None:
    public, private = doors
    for name in ("bimadi:8090", "bimadi.example.ts.net:8090", "192.0.2.7:8090", "[fd7a::1]:8090"):
        seen = httpx.get(f"{private}/api/v1/admin/overview", headers={"Host": name})
        assert seen.status_code == 200 and seen.json()["needs_token"] is False, name
        assert httpx.get(f"{private}/api/v1/admin/inbox", headers={"Host": name}).status_code == 200
    # 남의 이름으로 이 문에 닿은 것(DNS 되돌리기)과 공개 문은 보여 주지 않는다
    for name in ("evil.example:8090", "evil.example", "ts.net.evil.example:8090", "printer:8090"):
        seen = httpx.get(f"{private}/api/v1/admin/overview", headers={"Host": name})
        assert seen.status_code == 401, name
    # 누가 공개 주소를 이 문에 잘못 이으면 다시 토큰을 묻는다
    for proxied in ("X-Forwarded-For", "CF-Connecting-IP", "Tailscale-Funnel-Request"):
        seen = httpx.get(
            f"{private}/api/v1/admin/inbox", headers={"Host": "bimadi:8090", proxied: "1"}
        )
        assert seen.status_code == 401, proxied
    assert httpx.get(f"{public}/api/v1/admin/overview").status_code == 404


def test_commands_still_need_the_token(doors: tuple[str, str]) -> None:
    _, private = doors
    for path in ("/api/v1/admin/sync", "/api/v1/admin/import"):
        assert httpx.post(private + path, json={}).status_code == 404, path


def test_production_separates_the_doors_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SESSION_SECRET", "x")
    monkeypatch.delenv("ADMIN_PORT", raising=False)
    monkeypatch.setenv("HOMELAB_ENV", "prod")
    assert AppConfig.from_env().admin_port == ADMIN_PORT
    monkeypatch.setenv("HOMELAB_ENV", "production")
    assert AppConfig.from_env().admin_port == ADMIN_PORT
    monkeypatch.setenv("HOMELAB_ENV", "dev")
    assert AppConfig.from_env().admin_port == 0
    monkeypatch.setenv("ADMIN_PORT", "4000")
    monkeypatch.setenv("PORT", "4000")
    assert AppConfig.from_env().admin_port == CLOSED_PORT


def test_the_private_door_listens_only_inside(tmp_path: Path) -> None:
    from app.server import _admin_socket

    port = _free_port()
    [door] = _admin_socket(port)
    assert door.getsockname() == ("127.0.0.1", port)
    assert _admin_socket(port) == []  # 이미 쓰는 포트여도 서비스는 뜬다
    door.close()
    assert _admin_socket(0) == [] and _admin_socket(CLOSED_PORT) == []


def test_signing_in_through_the_private_door_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """전용 문은 Tailscale 안의 http라 https에서만 쓰는 쿠키를 주면 로그인이 남지 않는다."""
    for name, value in {"DATA_DIR": str(tmp_path), "TESTING": "1", "ADMIN_TOKEN": TOKEN}.items():
        monkeypatch.setenv(name, value)
    config = replace(
        AppConfig.from_env(), testing=False, sync_enabled=False, public_base_url="https://b.example"
    )
    for port, secure in ((ADMIN_PORT, False), (0, True)):
        app = create_app(replace(config, admin_port=port))
        client = TestClient(app, base_url=f"http://bimadi:{ADMIN_PORT}")
        sent = client.post("/api/v1/admin/session", json={"token": TOKEN})
        assert sent.status_code == 200
        assert ("secure" in sent.headers["set-cookie"].lower()) is secure
        assert "httponly" in sent.headers["set-cookie"].lower()
        inside = client.get("/api/v1/admin/overview").status_code
        assert inside == (401 if secure else 200)
