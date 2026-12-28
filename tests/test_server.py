from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures import build_sample_notices
from tests.support.pages import write_pages


@pytest.fixture
def settings(tmp_path: Path) -> dict[str, str]:
    # 화면을 짓지 않은 곳에서도 돌게 화면 하나를 직접 만든다
    built = (
        '<head><meta property="og:title" content="비마디">'
        '<meta property="og:description" content="소개"></head>화면'
    )
    static = write_pages(tmp_path / "static", "notice", "ask/view", "theme", html=built)
    return {"STATIC_DIR": str(static), "HOMELAB_SHA": "abcdef012345", "HOMELAB_ENV": "smoke"}


def test_healthz(client):
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.text == "ok\n"
    head = client.head("/healthz")
    assert head.status_code == 200


def test_index_shows_build_and_visitor(client):
    res = client.get("/", headers={"Tailscale-User-Login": "me@example.com"})
    assert res.status_code == 200
    assert "abcdef012345" in res.text
    assert "smoke" in res.text
    assert "me@example.com" in res.text


def test_guest_without_header(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "손님" in res.text


def test_visitor_is_escaped(client):
    res = client.get("/", headers={"Tailscale-User-Login": "<script>x</script>"})
    assert res.status_code == 200
    assert "<script>x</script>" not in res.text
    assert "&lt;script&gt;x&lt;/script&gt;" in res.text


def test_notice_og_meta_is_escaped(client):
    client.app.state.container.notice_repo.upsert_many(build_sample_notices())
    res = client.get("/notices/seed-53853")
    assert res.status_code == 200
    for name in ("og:title", "og:description"):
        assert res.text.count(f'property="{name}"') == 1
    assert 'name="twitter:title"' in res.text
    assert 'name="twitter:description"' in res.text
    assert "<title>" in res.text and "휴학" in res.text


@pytest.mark.today("2026-12-28")
def test_query_routes_share_the_same_tags_and_never_reflect_raw_input(client):
    import json

    from app.adapters.question_source import FAQ, LINKS

    container = client.app.state.container
    container.notice_repo.upsert_many(build_sample_notices())
    faq_bytes = json.dumps(
        {
            "entries": [
                {
                    "id": "q-test-leave",
                    "category": "학적변동",
                    "questions": ["휴학 신청은 어떻게 하나요?"],
                    "answer": "개강 전 기간에 KLAS에서 신청합니다. 서류가 있으면 함께 냅니다.",
                    "sources": [{"title": "학칙 제32조", "url": "https://rule.kw.ac.kr/a"}],
                }
            ]
        },
        ensure_ascii=False,
    ).encode("utf-8")
    links_bytes = json.dumps({"links": {}}).encode("utf-8")
    container.questions._repo.replace(1, {FAQ: faq_bytes, LINKS: links_bytes})

    direct = client.get("/notices/seed-53853")
    by_query = client.get("/notice/?id=seed-53853")
    by_short = client.get("/n/seed-53853")
    assert direct.status_code == by_query.status_code == by_short.status_code == 200
    for tag in ('property="og:title"', 'property="og:description"', 'name="twitter:title"'):
        assert tag in by_query.text
    assert direct.text == by_query.text == by_short.text

    asked = client.get("/ask/view/?id=q-test-leave")
    assert asked.status_code == 200
    assert "<title>휴학 신청은 어떻게 하나요? | 비마디</title>" in asked.text
    assert 'property="og:title" content="휴학 신청은 어떻게 하나요? | 비마디"' in asked.text
    assert 'property="og:description" content="개강 전 기간에 KLAS에서 신청합니다."' in asked.text
    assert 'name="twitter:description" content="개강 전 기간에 KLAS에서 신청합니다."' in asked.text

    themed = client.get("/theme/?id=leave&case=leave")
    assert themed.status_code == 200
    assert "<title>휴학 | 비마디</title>" in themed.text
    assert 'property="og:title" content="휴학 | 비마디"' in themed.text
    assert "2.26" in themed.text

    # 없는 번호나 악성 문자열은 기본 태그를 유지하고 HTML에 그대로 넣지 않는다
    from urllib.parse import quote

    q_payload = quote('"><script>alert(1)</script>', safe="")
    path_payload = quote('"><img src=x onerror=alert(1)>', safe="")
    for bad in (
        f"/notice/?id={q_payload}",
        f"/notices/{path_payload}",
        f"/n/{path_payload}",
        f"/ask/view/?id={q_payload}",
        f"/theme/?id={q_payload}",
        f"/theme/?id=leave&case={q_payload}",
    ):
        page = client.get(bad)
        assert page.status_code == 200, bad
        assert "<script>" not in page.text
        assert "alert(1)" not in page.text
        assert 'property="og:title" content="비마디"' in page.text


def test_share_pages_do_not_reuse_cache_or_etag_across_items(client):
    client.app.state.container.notice_repo.upsert_many(build_sample_notices())
    first = client.get("/notice/?id=seed-53853")
    assert first.status_code == 200
    assert first.headers["cache-control"] == "private, no-cache"
    etag = first.headers.get("etag", 'W/"anything"')

    second = client.get("/notice/?id=seed-unhae-2027", headers={"If-None-Match": etag})
    assert second.status_code == 200
    assert second.headers["cache-control"] == "private, no-cache"
    assert "운해장학금" in second.text and "휴학 일정" not in second.text


def test_unknown_routes_return_404_page_while_known_and_legacy_routes_work(client, tmp_path):
    static = write_pages(tmp_path / "static", "upcoming", "campus", "reservations", "_next/static")
    (static / "404.html").write_text(
        '<head></head><body><h2>페이지를 찾을 수 없어요</h2><a href="/">홈</a></body>',
        encoding="utf-8",
    )
    for name in ("sw.js", "manifest.webmanifest", "_next/static/chunk.js"):
        (static / name).write_text("1", encoding="utf-8")

    for missing in (
        "/no-such-page",
        "/unknown/deep/",
        "/_next/static/missing.js",
        "/404",
        "/404.html",
    ):
        res = client.get(missing)
        assert res.status_code == 404, missing
        assert "페이지를 찾을 수 없어요" in res.text
        assert 'href="/"' in res.text

    api_missing = client.get("/api/v1/no-such-api")
    assert api_missing.status_code == 404
    assert api_missing.headers["content-type"].startswith("application/json")

    for ok_path in (
        "/healthz",
        "/sw.js",
        "/manifest.webmanifest",
        "/_next/static/chunk.js",
        "/upcoming/",
        "/campus/",
        "/reservations/",
        "/n/unknown-notice-id",
        "/notices/unknown-notice-id",
        "/notice/?id=unknown-notice-id",
    ):
        assert client.get(ok_path).status_code == 200, ok_path
