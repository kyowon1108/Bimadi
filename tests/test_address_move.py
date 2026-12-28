"""새 주소로 옮기기: 옛 주소의 화면만 넘기고, 로그인과 찜은 한 번 쓰는 표로 옮긴다."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.app_factory import create_app
from app.config import DEFAULT_PUBLIC_URL, AppConfig
from app.domain.notice import Notice
from tests.support.notices import make_notice as _notice
from tests.support.pages import write_pages
from tests.support.people import count_people as _people, me as _me, saved_ids as _saved

OLD = "https://old.example"
NEW = DEFAULT_PUBLIC_URL
FROM_OLD = {"referer": f"{OLD}/"}
CAME_FROM_OLD = '<meta name="bimadi-came-from-old"'


@pytest.fixture
def settings(tmp_path: Path) -> dict[str, str]:
    static = write_pages(
        tmp_path / "static", "list", "saved", "notice", html="<head></head>앱 화면"
    )
    (static / "app.js").write_text("1", encoding="utf-8")
    return {
        "STATIC_DIR": str(static),
        "KAKAO_CLIENT_ID": "x",
        "PUBLIC_BASE_URL": NEW,
        "OLD_PUBLIC_URLS": OLD,
    }


@pytest.fixture
def notices() -> list[Notice]:
    return [_notice("n1"), _notice("n2")]


def _at(app, base: str) -> TestClient:
    return TestClient(app, base_url=base, follow_redirects=False)


def _guest(client: TestClient, notice_id: str, **profile: object) -> str:
    made = client.post("/api/v1/auth/quick-start", json=profile).json()["student"]
    body = {"notice_id": notice_id, "deadline_label": "", "ends_at": ""}
    assert client.post("/api/v1/bookmarks", json=body).status_code == 200
    return made["id"]


def _ticket(client: TestClient) -> str:
    return client.post("/api/v1/move/ticket").json()["ticket"]


def _move(client: TestClient, ticket: str, to: str = "/") -> str:
    """표를 내고 새 주소에 들어온다. 다음에 갈 주소를 준다."""
    sent = client.get("/move", params={"ticket": ticket, "to": to}, headers=FROM_OLD)
    assert sent.status_code == 302 and sent.headers["cache-control"] == "no-store"
    return sent.headers["location"]


def test_only_pages_of_the_old_address_move(app) -> None:
    old, new = _at(app, OLD), _at(app, NEW)
    for path in ("/", "/list/?q=장학", "/saved/", "/index.html", "/?kakao=ok"):
        page = old.get(path)
        assert page.status_code == 200 and "앱 화면" not in page.text and NEW in page.text
        assert page.headers["cache-control"] == new.get(path).headers["cache-control"]
        assert "앱 화면" in new.get(path).text
    assert old.get("/healthz").text == "ok\n"
    assert old.get("/api/v1/meta").status_code == 200
    assert old.get("/app.js").text == "1"  # 열어 둔 옛 화면이 쓰는 파일
    assert "앱 화면" in old.get("/?kakao=terms").text  # 가입이 끝난 뒤에 넘긴다


def test_shared_links_still_show_the_notice(app) -> None:
    page = _at(app, OLD).get("/notices/n1").text
    assert "공지 n1 | 비마디" in page and f'content="{NEW}/notices/n1"' in page
    assert f'href="{NEW}/notices/n1"' in page


def test_nothing_moves_until_the_base_address_changes(config: AppConfig) -> None:
    app = create_app(replace(config, public_base_url=OLD))
    for base in (OLD, NEW):
        assert "앱 화면" in _at(app, base).get("/").text
        assert _at(app, base).post("/api/v1/move/ticket").status_code == 404


def test_nothing_moves_when_no_old_address_is_set(config: AppConfig, monkeypatch) -> None:
    app = create_app(config)
    app.state.container.notice_repo.upsert_many([_notice("n1")])
    before = _at(app, OLD)
    _guest(before, "n1")
    ticket = _ticket(before)
    monkeypatch.delenv("OLD_PUBLIC_URLS")
    app = create_app(AppConfig.from_env())
    old, new = _at(app, OLD), _at(app, NEW)
    assert "앱 화면" in old.get("/").text
    assert old.post("/api/v1/move/ticket").status_code == 404
    assert old.get("/api/v1/move/done").status_code == 404
    new.get("/move", params={"ticket": ticket}, headers=FROM_OLD)
    assert _me(new) is None
    assert CAME_FROM_OLD not in new.get("/", headers=FROM_OLD).text


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("", ()),
        (" , ", ()),
        ("old.example", ()),
        ("http://old.example", ()),
        (" https://Old.example/ ", (OLD,)),
        (f"{OLD},https://older.example", (OLD, "https://older.example")),
    ],
)
def test_only_https_addresses_are_read(config, monkeypatch, written: str, read) -> None:
    monkeypatch.setenv("OLD_PUBLIC_URLS", written)
    assert AppConfig.from_env().old_public_urls == read


def test_the_page_is_told_only_when_someone_comes_from_the_old_address(app) -> None:
    """화면은 이 표시가 있을 때만 주소 뒤에 붙어 온 테마와 알림을 받는다."""
    new = _at(app, NEW)
    assert CAME_FROM_OLD in new.get("/", headers=FROM_OLD).text
    assert CAME_FROM_OLD in new.get("/notices/n1", headers=FROM_OLD).text
    for came in (None, "https://evil.example/", f"{OLD}.evil/", f"{NEW}/", "http://old.example/"):
        page = new.get("/list/", headers={"referer": came} if came else {}).text
        assert "앱 화면" in page and CAME_FROM_OLD not in page and OLD not in page


def test_the_page_cannot_be_broken_by_the_address(app) -> None:
    page = _at(app, OLD).get('/list/?q="><script>alert(1)</script>').text
    assert "<script>alert" not in page


@pytest.mark.parametrize(
    "path",
    [
        "/__NEW__%20autofocus%20tabindex=1%20onfocus=alert(1)%20x=",
        "/__NONCE__%22%20onfocus=alert(1)",
        "/%22%20onfocus=alert(1)%20x=%22",
        "/notices/%22%3E%3Cscript%3Ealert(1)%3C/script%3E",
        "/list/?q=__NEW__%20onfocus=alert(1)&__LINK__",
    ],
)
def test_words_in_the_address_never_become_markup(app, path: str) -> None:
    page = _at(app, OLD).get(path)
    tag = page.text.split("<body>")[1].split("</a>")[0].strip()
    assert tag.count('"') == 2 and tag.startswith(f'<a href="{NEW}/') and tag.endswith("bimadi.app")
    assert " onfocus" not in tag and page.text.count("<script") == 1
    policy = page.headers.get_list("content-security-policy")
    nonce = page.text.split('nonce="')[1].split('"')[0]
    assert any(f"script-src 'nonce-{nonce}'" in p for p in policy)
    assert "unsafe-inline" not in " ".join(policy).split("script-src")[1].split(";")[0]


def test_the_old_sign_in_is_erased_only_after_arriving(app) -> None:
    """넘기다 끊긴 손님은 옛 로그인이 남고, 옮긴 사람은 옛 링크로 되살아나지 않는다."""
    old, new = _at(app, OLD), _at(app, NEW)
    _guest(old, "n1")
    ticket = _ticket(old)
    assert _me(old) is not None
    link = _move(new, ticket, "/saved/?x=1")
    assert link.startswith(f"{OLD}/api/v1/move/done?")
    back = old.get(link)
    assert back.headers["location"] == f"{NEW}/saved/?x=1" and _me(old) is None
    assert _ticket(old) == "" and _saved(new) == {"n1"}


def test_nobody_can_erase_the_sign_in_of_another(app) -> None:
    mine, other, new = _at(app, OLD), _at(app, OLD), _at(app, NEW)
    _guest(mine, "n1")
    _guest(other, "n2")
    link = _move(new, _ticket(other), "/")
    for address in (link, "/api/v1/move/done?to=/", "/api/v1/move/done?proof=x&to=//evil.example"):
        assert mine.get(address).headers["location"] == f"{NEW}/" and _me(mine) is not None
    assert new.get("/api/v1/move/done").status_code == 404


def test_the_old_address_still_works_when_the_new_one_is_down(app) -> None:
    assert "앱 화면" in _at(app, OLD).get("/list/?q=a&stay=1").text
    assert _at(app, NEW).get("/healthz").headers["access-control-allow-origin"] == "*"


def test_a_guest_keeps_what_was_saved(app) -> None:
    old, new = _at(app, OLD), _at(app, NEW)
    who = _guest(old, "n1", department="법학부", grade=2)
    _move(new, _ticket(old), "/saved/?x=1")
    assert _me(new)["id"] == who and _saved(new) == {"n1"} and _people(app) == 1


def test_a_ticket_works_once_and_only_as_a_ticket(app) -> None:
    old = _at(app, OLD)
    _guest(old, "n1")
    ticket, cookie = _ticket(old), old.cookies["bimadi_session"]
    first, second, third, fourth = (_at(app, NEW) for _ in range(4))
    first.get("/move", params={"ticket": ticket}, headers=FROM_OLD)
    second.get("/move", params={"ticket": ticket}, headers=FROM_OLD)
    assert _me(first) is not None and _me(second) is None
    third.get("/move", params={"ticket": cookie}, headers=FROM_OLD)  # 로그인 쿠키는 표가 아니다
    assert _me(third) is None
    fourth.cookies.set("bimadi_session", _ticket(old))  # 표는 로그인 쿠키가 아니다
    assert _me(fourth) is None


def test_an_old_ticket_is_refused(app, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.adapters.auth import kakao_oauth

    old, new = _at(app, OLD), _at(app, NEW)
    _guest(old, "n1")
    ticket, real = _ticket(old), kakao_oauth.time.time
    monkeypatch.setattr(kakao_oauth.time, "time", lambda: real() + 200)
    new.get("/move", params={"ticket": ticket}, headers=FROM_OLD)
    assert _me(new) is None


@pytest.mark.parametrize(
    "came", [None, "https://evil.example/", f"{OLD}.evil/", f"{NEW}/", "http://" + OLD[8:] + "/"]
)
def test_nobody_can_hand_over_their_own_ticket(app, came: str | None) -> None:
    """남의 표로 들어오면 내 찜이 남의 계정에 쌓인다. 옛 주소에서 온 사람만 받는다."""
    attacker, victim = _at(app, OLD), _at(app, NEW)
    _guest(attacker, "n1")
    headers = {"referer": came} if came else {}
    sent = victim.get("/move", params={"ticket": _ticket(attacker), "to": "/"}, headers=headers)
    assert sent.status_code == 302 and _me(victim) is None


@pytest.mark.parametrize(
    "to",
    [
        "https://evil.example",
        "//evil.example",
        "/\\evil",
        "/move?ticket=x",
        "/move/",
        "/%6Dove?ticket=x",
        "/x/../move",
        "/./move",
        "/MOVE",
        "/api/v1/me",
        "/x/../api/v1/me",
    ],
)
def test_it_never_leads_elsewhere(app, to: str) -> None:
    sent = _at(app, NEW).get("/move", params={"to": to}, headers=FROM_OLD)
    assert sent.headers["location"] == "/"


def test_two_guests_become_one(app) -> None:
    old, new = _at(app, OLD), _at(app, NEW)
    _guest(old, "n1", department="법학부")
    _guest(new, "n2", grade=3)
    new.get("/move", params={"ticket": _ticket(old)}, headers=FROM_OLD)
    me = _me(new)
    assert (me["department"], me["grade"]) == ("법학부", 3)
    assert _saved(new) == {"n1", "n2"} and _people(app) == 1


@pytest.mark.parametrize("member_side", ["old", "new"])
def test_a_guest_joins_the_member(app, member_side: str) -> None:
    old, new = _at(app, OLD), _at(app, NEW)
    ids = {"old": _guest(old, "n1"), "new": _guest(new, "n2")}
    with app.state.container.db.connection() as conn:
        conn.execute("UPDATE students SET kakao_id='7' WHERE id=?", (ids[member_side],))
    new.get("/move", params={"ticket": _ticket(old)}, headers=FROM_OLD)
    assert _me(new)["id"] == ids[member_side] and _me(new)["is_kakao_linked"]
    assert _saved(new) == {"n1", "n2"} and _people(app) == 1


def test_two_members_are_never_mixed(app) -> None:
    old, new = _at(app, OLD), _at(app, NEW)
    mine, other = _guest(new, "n2"), _guest(old, "n1")
    with app.state.container.db.connection() as conn:
        conn.execute("UPDATE students SET kakao_id=id")
    new.get("/move", params={"ticket": _ticket(old)}, headers=FROM_OLD)
    assert _me(new)["id"] == mine != other and _saved(new) == {"n2"} and _people(app) == 2


def test_an_old_link_still_shows_its_preview(app, config: AppConfig) -> None:
    """메신저는 스크립트를 돌리지 않는다. 넘기는 화면에 제목과 그림이 있어야 한다."""
    tags = (
        '<meta name="description" content="소개"/><meta property="og:title" content="비마디"/>'
        '<meta property="og:image" content="https://bimadi.app/og.png"/>'
        '<meta name="twitter:title" content="비마디"/><meta name="twitter:image" content="x"/>'
    )
    page = f'<html><head><meta name="viewport" content="v"/>{tags}</head>앱 화면</html>'
    for name in ("", "list", "notice"):
        (config.static_dir / name / "index.html").write_text(page, encoding="utf-8")
    with TestClient(app, base_url=OLD) as old, TestClient(app, base_url=NEW) as new:
        for path in ("/", "/list/"):
            moving = old.get(path).text
            assert "/move" in moving and "앱 화면" not in moving
            assert all(tag in moving for tag in tags.replace("/><", "/>\n<").split("\n")), path
            assert moving.count("viewport") == 1
        for client in (old, new):
            shared = client.get("/notices/n1").text
            assert 'og:title" content="공지 n1 | 비마디"' in shared and "og:image" in shared
            assert 'twitter:title" content="공지 n1 | 비마디"' in shared
            assert shared.count("og:title") == 1 and shared.count("twitter:title") == 1
