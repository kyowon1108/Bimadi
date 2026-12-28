"""본문을 문단과 표로 옮기기. 글자 조각마다 줄이 바뀌거나 표의 칸이 풀리면 안 된다."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.board_parsers import RawNoticeListItem, _extract_attachments_and_images
from app.adapters.crawler.body_blocks import read_body, read_plain
from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import SqliteNoticeRepository
from app.domain.notice import Notice, NoticePurpose
from app.services import sync_service
from app.services._sync_support import StreamFetchResult

URL = "https://biz.kw.ac.kr/community/notice.php?BoardMode=view&UID=9"


def _read(html: str) -> dict:
    return read_body(BeautifulSoup(f"<div>{html}</div>", "html.parser").div, URL)


def _blocks(html: str) -> list[dict]:
    return _read(html)["blocks"]


def test_split_letters_stay_on_one_line() -> None:
    html = (
        "<p><span>AI Agentic</span><span> Web</span> <span>App</span><span>의</span> 이해</p>"
        "<p>둘째 줄<br>셋째 줄</p><p>&nbsp;</p><p>새 문단</p>"
    )
    assert _blocks(html) == [
        {"text": "AI Agentic Web App의 이해\n둘째 줄\n셋째 줄"},
        {"text": "새 문단"},
    ]


def test_table_keeps_cells_headers_and_merged_cells() -> None:
    html = """앞글<table><tr><td colspan="3">교육 세부 내용</td></tr>
    <tr><td style="background-color: #ddd">주제</td><td bgcolor="#ddd">차시</td><th>내용</th></tr>
    <tr><td rowspan="2"><p>이해</p></td><td>1</td><td><p>- 변화</p><p>- 실습</p></td></tr>
    <tr><td>2</td><td style="background:#fff">도구</td></tr></table>뒷글"""
    assert _blocks(html) == [
        {"text": "앞글"},
        {"text": "교육 세부 내용"},
        {
            "rows": [
                [
                    {"text": "주제", "head": True},
                    {"text": "차시", "head": True},
                    {"text": "내용", "head": True},
                ],
                [{"text": "이해", "rows": 2}, {"text": "1"}, {"text": "- 변화\n- 실습"}],
                [{"text": "2"}, {"text": "도구"}],
            ]
        },
        {"text": "뒷글"},
    ]


def test_first_bold_row_is_a_header_and_empty_rows_are_dropped() -> None:
    html = """<table><tr><td><b>구분</b></td><td><span style="font-weight:700">금액</span></td></tr>
    <tr><td>A</td><td>10만원</td></tr><tr><td> </td><td></td></tr></table>"""
    assert _blocks(html) == [
        {
            "rows": [
                [{"text": "구분", "head": True}, {"text": "금액", "head": True}],
                [{"text": "A"}, {"text": "10만원"}],
            ]
        }
    ]


def test_layout_tables_become_paragraphs() -> None:
    inner = "<table><tr><td>이름</td><td>값</td></tr></table>"
    assert _blocks("<table><tr><td>테두리 안 글</td></tr></table>") == [{"text": "테두리 안 글"}]
    assert _blocks(f"<table><tr><td>글{inner}</td><td>옆</td></tr></table>") == [
        {"text": "글"},
        {"rows": [[{"text": "이름"}, {"text": "값"}]]},
        {"text": "옆"},
    ]


def test_lists_comments_and_hidden_text() -> None:
    html = """<!--[hwpjson]{...}--><script>x()</script><p style="display: none">숨김</p>
    <ul><li><p>첫째</p></li><li>※ 둘째</li></ul><ol><li>가</li><li>나</li></ol>"""
    assert _blocks(html) == [{"text": "- 첫째\n※ 둘째\n1. 가\n2. 나"}]


def test_only_web_links_are_kept() -> None:
    html = """<a href="/apply">신청</a><a href="javascript:x()">누르기</a>
    <a href="mailto:a@kw.ac.kr">메일</a><a href="https://a:b@x.kr/">이상함</a>"""
    page = read_body(BeautifulSoup(f"<div>{html}</div>", "html.parser").div, URL)
    assert page["links"] == [
        {"text": "신청", "url": "https://biz.kw.ac.kr/apply", "block": 0, "nth": 0}
    ]
    assert page["blocks"] == [{"text": "신청누르기 메일이상함"}]


def test_links_say_which_block_they_are_in() -> None:
    html = """<p>참가신청 기간</p><p><a href="https://a.kr/x_(1))">참가신청</a></p>
    <table><tr><td>주소</td><td><a href="https://b.kr/">여기</a></td></tr></table>"""
    page = read_body(BeautifulSoup(f"<div>{html}</div>", "html.parser").div, URL)
    assert [(x["url"], x["block"]) for x in page["links"]] == [
        ("https://a.kr/x_(1)", 0),
        ("https://b.kr/", 1),
    ]
    assert page["blocks"][1]["rows"][0][1] == {"text": "여기"}


def test_broken_tables_lose_and_repeat_nothing() -> None:
    assert _blocks("<table><tr><td>a<td>b<tr><td>c<td>d</table>") == [
        {"rows": [[{"text": "a"}, {"text": "b"}], [{"text": "c"}, {"text": "d"}]]}
    ]
    html = """<table><caption>신청 마감 12/31</caption><tr><td rowspan="3">가</td><td>1</td></tr>
    <tr></tr><tr><td>2</td></tr><tr style="display:none"><td>숨김</td><td>x</td></tr></table>"""
    assert _blocks(html) == [
        {"text": "신청 마감 12/31"},
        {"rows": [[{"text": "가", "rows": 2}, {"text": "1"}], [{"text": "2"}]]},
    ]
    assert _blocks('<p style="backface-visibility:hidden">보임</p><pre>가\n나</pre>') == [
        {"text": "보임\n가\n나"},
    ]


def test_long_table_is_cut_not_dropped() -> None:
    rows = "".join(f"<tr><td>{i:06d}</td><td>123456</td></tr>" for i in range(1800))
    blocks = _blocks(f"<p>안내</p><table>{rows}</table><p>끝</p>")
    assert blocks[0] == {"text": "안내"} and 1600 < len(blocks[1]["rows"]) < 1800


def test_unreadable_page_is_empty_not_an_error() -> None:
    assert _blocks("<span>" * 3000 + "글") == []
    assert _blocks('<table><tr><td rowspan="²">가</td><td>나</td></tr></table>') == [
        {"rows": [[{"text": "가"}, {"text": "나"}]]}
    ]


def test_numbers_split_across_cells_are_masked() -> None:
    masked = PiiRedactor().redact_rows(
        [
            ["수험번호", "20231234"],
            ["010", "1234", "5678"],
            ["900101", "-1234567"],
            ["문의", "02-940-5022"],
            ["금액", "1,000,000원"],
        ]
    )
    assert masked == [
        ["수험번호", "[번호]"],
        ["[번호]", "[번호]", "[번호]"],
        ["[번호]", "-[번호]"],
        ["문의", "02-940-5022"],
        ["금액", "1,000,000원"],
    ]
    assert PiiRedactor().redact_rows([["이름", "학번"], ["가", "19981234"], ["나", "미정"]]) == [
        ["이름", "학번"],
        ["가", "[번호]"],
        ["나", "미정"],
    ]


def test_images_that_need_a_login_are_left_out() -> None:
    html = """<div class="view_con"><img src="https://wmail.kw.ac.kr/download3?filename=a">
    <img src="/upload/poster.jpg"></div>"""
    node = BeautifulSoup(html, "html.parser")
    images = _extract_attachments_and_images(node, node, URL)[1]
    assert [i.source_url for i in images] == ["https://biz.kw.ac.kr/upload/poster.jpg"]


def test_plain_posts_keep_their_blank_lines() -> None:
    assert read_plain("첫째\r\n둘째\r\n\r\n\r\n셋째  글")["blocks"] == [
        {"text": "첫째\n둘째"},
        {"text": "셋째 글"},
    ]
    assert read_body(None, URL)["blocks"] == []


def test_old_notices_get_a_body_without_another_analysis(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = client.app.state.container
    sync, today = container.sync_service, date.today().isoformat()
    clock = [1_798_250_000.0]
    container.politeness._time_fn = lambda: clock[0]
    post = """<div class="view_con"><p><span>장학</span><span>생</span> 010-1234-5678</p>
    <table><tr><td>금액</td><td>10만원</td></tr></table></div>"""
    asked: list[str] = []
    state = {"status": "ok"}

    def fake(**kw) -> StreamFetchResult:
        asked.append(kw["url"])
        return StreamFetchResult(
            status=state["status"], content=post.encode(), content_type="text/html"
        )

    monkeypatch.setattr(sync_service, "stream_validated_url", fake)
    sync.save_listed(
        [
            RawNoticeListItem(
                notice_id="dept-biz-9",
                source_board="dept-biz",
                board_label="경영학부",
                department="경영학부",
                college="경영대학",
                title="장학생 모집",
                source_url=URL,
                posted_at=today,
                updated_at=today,
            )
        ]
    )
    sync.read_waiting(since="2020-01-01")
    before = container.notice_repo.get_by_id("dept-biz-9")
    assert before.detail_fetched and container.notice_repo.list_without_body() == []

    with container.db.connection() as conn:
        conn.execute("UPDATE notice_bodies SET version=0, body_json='{}'")
    assert client.get("/api/v1/notices/dept-biz-9").json()["body"] is None
    monkeypatch.setattr(sync._analyzer, "analyze", lambda **_: pytest.fail("다시 분석했다"))

    state["status"] = "http_500"
    for _ in range(4):  # 열리지 않는 글에 매달리지 않는다
        clock[0] += 60
        sync.read_waiting(since="2020-01-01")
    assert len(asked) == 2

    state["status"] = "ok"
    good, post = post, "<html>점검 중입니다</html>"  # 점검 화면을 본문으로 남기지 않는다
    sync._body_later.clear()
    clock[0] += 60
    assert sync.read_waiting(since="2020-01-01") == 0
    assert client.get("/api/v1/notices/dept-biz-9").json()["body"] is None

    post = good
    sync._body_later.clear()
    with monkeypatch.context() as broken:  # 읽다가 멈춘 글도 뒤로 미룬다
        broken.setattr(sync, "_read_original", lambda _: 1 / 0)
        assert sync.read_waiting(since="2020-01-01") == 0
    assert "dept-biz-9" in sync._body_later

    sync._body_later.clear()
    clock[0] += 60
    assert sync.read_waiting(since="2020-01-01") == 1
    body = client.get("/api/v1/notices/dept-biz-9").json()["body"]
    assert body["blocks"][0]["text"].startswith("장학생 ")
    assert "1234-5678" not in body["blocks"][0]["text"]
    assert body["blocks"][1] == {"rows": [[{"text": "금액"}, {"text": "10만원"}]]}
    assert container.notice_repo.get_by_id("dept-biz-9") == before
    clock[0] += 60
    assert sync.read_waiting(since="2020-01-01") == 0


def _linked(page: dict, link: dict) -> str:
    """화면이 링크를 찾는 방법. 그 칸에서 같은 글자가 nth번째로 나오는 자리의 앞말."""
    block = page["blocks"][link["block"]]
    text = block["text"] if "row" not in link else block["rows"][link["row"]][link["col"]]["text"]
    at = -1
    for _ in range(link["nth"] + 1):
        at = text.index(link["text"], at + 1)
    return text[:at]


def test_links_with_the_same_words_keep_their_own_places() -> None:
    page = _read(
        "<p>신청 방법: 서울 <a href='/a'>바로가기</a> / 부산 <a href='/b'>바로가기</a></p>"
        "<table><tr><td>가</td><td><a href='/c'>신청하기</a></td></tr>"
        "<tr><td>나</td><td><a href='/d'>신청하기</a></td></tr></table>"
        "<p>신청은 여기서 <a href='/e'>신청</a></p>"
    )
    found = {x["url"][-1]: x for x in page["links"]}
    assert _linked(page, found["a"]).endswith("서울 ")
    assert _linked(page, found["b"]).endswith("부산 ")
    assert [(found[k]["row"], found[k]["col"]) for k in "cd"] == [(0, 1), (1, 1)]
    assert _linked(page, found["e"]) == "신청은 여기서 "


def test_a_link_over_a_line_break_or_a_paragraph_is_found() -> None:
    page = _read(
        "<p><a href='/a'>신청서<br>내려받기</a></p><a href='/b'><p>문단 전체</p></a><p>끝</p>"
    )
    first, second = page["links"]
    assert first["text"] == "신청서\n내려받기" and _linked(page, first) == ""
    assert second["text"] == "문단 전체" and _linked(page, second) == "신청서\n내려받기\n"


@pytest.fixture
def keep(tmp_path: Path):
    """저장하면서 가린 뒤 화면이 받는 본문."""
    db = SqliteManager(tmp_path / "x.db")
    db.initialize()
    repo = SqliteNoticeRepository(db)
    day = "2026-12-01"
    names = ("dept-biz", "경영학부", "경영학부", "경영대학", "모집", "", "본문", URL, day, day)
    repo.upsert_many([Notice("n", *names, NoticePurpose.LIFE)])

    def run(html: str) -> dict:
        repo.save_body("n", _read(html))
        with db.connection() as conn:
            row = conn.execute("SELECT body_json FROM notice_bodies").fetchone()
        return json.loads(row["body_json"])

    return run


@pytest.mark.parametrize(
    ("html", "before"),
    [
        ("<p>문의 xxxx@gmail.com, 접수는 <a href='/a'>이메일</a>로</p>", "접수는 "),
        ("<p>xxxx@naver.com 또는 <a href='/a'>naver.com</a> (naver.com 검색)</p>", "또는 "),
        ("<p>회장 010-0000-1111, 채팅 <a href='/a'>010-0000-2222</a></p>", "채팅 "),
        ("<p>신청 <a href='/a'>신청</a> 문의 010-0000-1111</p>", "신청 "),
    ],
)
def test_masking_does_not_move_a_link(keep, html: str, before: str) -> None:
    page = keep(html)
    assert _linked(page, page["links"][0]).endswith(before)


def test_a_masked_number_does_not_leak_through_link_text(keep) -> None:
    page = keep(
        "<p>학번 <a href='/a'>20261234</a></p>"
        "<table><tr><td>이름</td><td>학번</td></tr><tr><td>가</td>"
        "<td><a href='/b'>20265678</a></td></tr></table>"
    )
    assert not re.search(r"\d{8}", json.dumps(page, ensure_ascii=False))


def test_links_past_the_cut_are_dropped() -> None:
    assert (
        _read(f"<p>{'가' * 19_990} <a href='/a'>신청하러 가는 긴 이름의 링크</a></p>")["links"]
        == []
    )
    page = _read(
        f"<table><tr><td>{'가' * 19_991}</td><td>나</td></tr>"
        "<tr><td>긴 이름의 신청 링크</td><td><a href='/a'>신청</a></td></tr></table>"
    )
    assert page["links"] == []


def test_unseen_characters_do_not_break_words() -> None:
    html = "<p>근면성실\u200b하게 <a href='/a'>신청\u200b하기</a></p>"
    html += "<p>\u200b</p><p>새 문단 👨\u200d💻</p>"
    page = _read(html)
    assert _blocks(html) == [{"text": "근면성실하게 신청하기"}, {"text": "새 문단 👨\u200d💻"}]
    assert page["links"][0]["text"] == "신청하기"


def test_missing_bodies_are_read_before_old_ones(tmp_path: Path) -> None:
    db = SqliteManager(tmp_path / "x.db")
    db.initialize()
    repo = SqliteNoticeRepository(db)

    def notice(name: str, day: str) -> Notice:
        names = ("dept-biz", "경영학부", "경영학부", "경영대학", name, "", "본문", URL, day, day)
        return Notice(name, *names, NoticePurpose.LIFE, detail_fetched=True)

    repo.upsert_many([notice("예전 방식", "2026-12-20"), notice("없음", "2026-12-01")])
    repo.save_body("예전 방식", _read("<p>글</p>"))
    with db.connection() as conn:
        conn.execute("UPDATE notice_bodies SET version=1")
    assert [n.id for n in repo.list_without_body()] == ["없음", "예전 방식"]


def test_unseen_characters_outside_cells_do_not_count() -> None:
    bold = "<tr><td><b>구분</b>\u200b</td><td><b>기간</b></td></tr>"
    html = f"<table>\u200b{bold}<tr><td>가</td><td>나</td></tr></table>"
    blocks = _blocks(html)
    assert len(blocks) == 1 and all(c["head"] for c in blocks[0]["rows"][0])
    assert read_plain("근면\u200b성실\n\u200b\n둘째")["blocks"] == [
        {"text": "근면성실"},
        {"text": "둘째"},
    ]
