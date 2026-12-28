"""두 주소가 함께 도는 동안: 로그인은 시작한 주소로 돌아오고, 지어낸 머리글은 믿지 않는다."""

from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

OLD, NEW = "bimadi.example.ts.net", "bimadi.app"
CALLBACK = "/api/v1/auth/kakao/callback"


@pytest.fixture
def settings() -> dict[str, str]:
    return {"KAKAO_CLIENT_ID": "x", "PUBLIC_BASE_URL": f"https://{OLD}"}


@pytest.fixture
def browser() -> dict[str, bool]:
    return {"follow_redirects": False}


@pytest.mark.parametrize(
    ("host", "comes_back"),
    [(OLD, OLD), (NEW, NEW), ("BIMADI.app", NEW), ("evil.example", OLD), ("bimadi.app.evil", OLD)],
)
def test_sign_in_returns_to_where_it_began(app, client, monkeypatch, host, comes_back) -> None:
    used: list[str] = []
    monkeypatch.setattr(
        app.state.container.auth_service._kakao,
        "exchange_code_and_fetch_profile",
        lambda _code, uri: used.append(uri) or ("7", "이름"),
    )
    away = client.get("/api/v1/auth/kakao/login", headers={"host": host}).headers["location"]
    asked = parse_qs(urlsplit(away).query)
    assert asked["redirect_uri"] == [f"https://{comes_back}{CALLBACK}"]
    cookie = client.cookies.get("bimadi_oauth_state") or ""
    client.get(
        CALLBACK,
        params={"code": "c", "state": asked["state"][0]},
        headers={"host": host, "cookie": f"bimadi_oauth_state={cookie}"},
    )
    assert used == asked["redirect_uri"]  # 카카오는 두 번 모두 같은 주소여야 받아 준다


@pytest.mark.parametrize(
    ("headers", "trusted"),
    [
        ({"host": OLD}, True),
        ({"host": NEW}, False),
        ({"host": f"www.{NEW}"}, False),
        ({"host": OLD, "cf-ray": "8f0-ICN"}, False),
    ],
)
def test_a_made_up_tailscale_name_is_ignored(client, headers, trusted) -> None:
    sent = headers | {"Tailscale-User-Login": "me@example.com"}
    assert ("me@example.com" in client.get("/", headers=sent).text) is trusted
    assert "me@example.com" not in client.get("/api/v1/meta", headers=sent).text


def test_a_made_up_visitor_address_is_not_used() -> None:
    """터널은 지어낸 주소 뒤에 진짜 주소를 붙인다. 맨 뒤의 것을 골라야 요청 제한이 맞는다."""
    seen: list[str] = []

    async def app(scope, _receive, _send) -> None:
        seen.append(scope["client"][0])

    guard = ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1,::1")
    for peer in ("127.0.0.1", "203.0.113.9"):
        scope = {
            "type": "http",
            "scheme": "http",
            "client": (peer, 1),
            "headers": [(b"x-forwarded-for", b"9.9.9.9,198.51.100.7")],
        }
        asyncio.run(guard(scope, None, None))  # type: ignore[arg-type]
    assert seen == ["198.51.100.7", "203.0.113.9"]


def test_the_server_trusts_only_its_own_network() -> None:
    text = Path("app/server.py").read_text(encoding="utf-8")
    assert 'forwarded_allow_ips="127.0.0.1,::1"' in text and "proxy_headers=True" in text


def test_push_identity_does_not_depend_on_the_address() -> None:
    """주소를 옮겨도 알림 열쇠가 같아야 이미 켠 알림이 끊기지 않는다."""
    from app.adapters.push.web_push import ServerIdentity

    old, new = (ServerIdentity("secret", f"https://{host}") for host in (OLD, NEW))
    assert old.public_key == new.public_key


@pytest.mark.parametrize(
    ("rel_path", "query", "expected"),
    [
        ("list", "q=장학금&tab=ask", "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=ask"),
        ("list", "q=장학금&tab=guide", "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=ask"),
        (
            "list",
            "q=장학금&purpose=money&sort=deadline",
            "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=notice&purpose=money&sort=deadline",
        ),
        (
            "list",
            "q=장학금&tab=past&page=2",
            "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=past&page=2",
        ),
        (
            "list",
            "q=장학금&tab=past&purpose=money",
            "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=past",
        ),
        ("list", "q=재수강", "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95"),
        ("list", "q=wkdgkrrma&exact=1", "/search/?q=wkdgkrrma&exact=1"),
        ("ask", "q=재수강", "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95"),
        ("ask", "q=재수강&tab=past", "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95&tab=past"),
        ("ask", "q=재수강&exact=1", "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95&exact=1"),
        ("list", "focus=search", "/search/"),
        ("list", "", None),
        ("list", "purpose=money&sort=deadline", None),
        ("list", "view=upcoming", None),
        ("ask", "", None),
    ],
)
def test_old_search_addresses_map_to_the_single_search_page(
    rel_path: str, query: str, expected: str | None
) -> None:
    from app.api.site import moved_search_address

    assert moved_search_address(rel_path, query) == expected


def test_old_search_pages_redirect_when_search_screen_is_built(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.api.app_factory import create_app
    from app.config import AppConfig
    from tests.support.pages import write_pages

    static = write_pages(tmp_path / "static", "list", "ask", "search", html="<head></head>{name}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STATIC_DIR", str(static))
    app = create_app(AppConfig.from_env())
    with TestClient(app, follow_redirects=False) as tc:
        ask_tab = tc.get("/list/?q=장학금&tab=ask")
        assert ask_tab.status_code == 302
        assert ask_tab.headers["location"] == "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=ask"

        filtered = tc.get("/list/?q=장학금&purpose=money&sort=deadline")
        assert filtered.status_code == 302
        assert (
            filtered.headers["location"]
            == "/search/?q=%EC%9E%A5%ED%95%99%EA%B8%88&tab=notice&purpose=money&sort=deadline"
        )

        from_guide = tc.get("/ask/?q=재수강")
        assert from_guide.status_code == 302
        assert from_guide.headers["location"] == "/search/?q=%EC%9E%AC%EC%88%98%EA%B0%95"

        browse = tc.get("/list/?purpose=money&sort=deadline")
        assert browse.status_code == 200
        assert "list" in browse.text
