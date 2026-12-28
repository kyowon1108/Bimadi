"""원문에 있는 그림이 화면까지 오는가. 모양은 2026년 12월 학교 게시판 원문에서 본 것이다."""

from __future__ import annotations

import base64
import io
from datetime import date
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageStat

from app.adapters.ai import image_prep
from app.adapters.ai.image_prep import fit_image, picture_look, split_poster
from app.adapters.crawler import asset_reader
from app.adapters.crawler.asset_reader import SafeImageCache
from app.adapters.crawler.board_parsers import DepartmentBoardParser, RawNoticeListItem
from app.adapters.crawler.body_images import download_url, unpack
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.config import AppConfig
from app.container import AppContainer
from app.domain.notice import NoticeImage
from app.services import sync_service
from app.services._sync_support import StreamFetchResult
from app.services.cover_picker import CoverPicker, looks_like_poster
from tests.support.ai import FakeAI

URL = "https://aicon.kw.ac.kr/administration/notice.php?admin_mode=read&no=3619"


def _bytes(image: Image.Image, kind: str = "PNG", **how) -> bytes:
    out = io.BytesIO()
    image.save(out, kind, **how)
    return out.getvalue()


def _poster(size: tuple[int, int] = (900, 1270)) -> Image.Image:
    image = Image.new("RGB", size, "#2b6cf0")
    draw = ImageDraw.Draw(image)
    width, height = size
    draw.rectangle((width // 10, height // 10, width * 9 // 10, height // 3), "#ffd54a")
    draw.ellipse((width // 4, height // 2, width * 3 // 4, height * 4 // 5), "#ff6b6b")
    return image


def _document() -> Image.Image:
    image = Image.new("RGB", (900, 1270), "white")
    draw = ImageDraw.Draw(image)
    for top in range(80, 1200, 60):
        draw.line((80, top, 820, top), "black", 3)
    return image


def _photo(size: tuple[int, int]) -> Image.Image:
    waves = [Image.effect_noise(size, 40) for _ in range(3)]
    return ImageChops.add(Image.merge("RGB", waves), Image.new("RGB", size, "#402000"))


def _inline(image: Image.Image) -> str:
    return "data:image/png;base64," + base64.b64encode(_bytes(image)).decode()


def _page(body: str, files: str = "") -> str:
    return (
        f'<table><tr><td class="view_td">{body}</td></tr></table>'
        f'<ul class="table_view_list">{files}</ul>'
    )


def _read(body: str, files: str = ""):
    return DepartmentBoardParser().parse_detail(_page(body, files), URL, group="B")


# ── 원문에서 그림 찾기 ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("tag", "found"),
    [
        ('<img src="/webedit/upload/a.png">', "https://aicon.kw.ac.kr/webedit/upload/a.png"),
        ('<img src="../data/a.png">', "https://aicon.kw.ac.kr/data/a.png"),
        ('<img src="http://chemng.kw.ac.kr/u/a.jpg">', "http://chemng.kw.ac.kr/u/a.jpg"),
        ('<img src="/img/blur.png" data-src="/u/a.png">', "https://aicon.kw.ac.kr/u/a.png"),
        ('<img srcset="/u/a.png 1x, /u/b.png 2x">', "https://aicon.kw.ac.kr/u/a.png"),
        ('<img src="https://img2.stibee.com/9_1.png">', "https://img2.stibee.com/9_1.png"),
        ('<img src="https://wmail.kw.ac.kr/download3?filename=a">', None),
        ('<img src="https://evil.example.com/a.png">', None),
        ('<img src="/images/common/ico_new.gif">', None),
        ('<img src="data:image/png;base64,@@@">', None),
        ("<img>", None),
    ],
)
def test_every_way_of_placing_a_picture(tag: str, found: str | None) -> None:
    assert [i.source_url for i in _read(tag).images] == ([found] if found else [])


def test_a_picture_pasted_into_the_text_gets_a_name_and_can_be_taken_out_again() -> None:
    poster, bullet = _inline(_poster()), _inline(Image.new("RGB", (16, 16), "red"))
    body = f'<p>안내</p><img src="{bullet}"><img src="{poster}"><img src="{poster}">'
    detail = _read(body)
    (image,), ((url, data),) = detail.images, detail.embedded
    assert image.source_url == url and data == _bytes(_poster())
    assert AllowlistedUrlGuard().validate(url, asset=True) == url
    assert download_url(url) == URL and download_url("https://a/b.png") == "https://a/b.png"
    assert unpack(url, _page(body).encode()) == data
    assert unpack(url, b"<html></html>") == b"" and unpack("https://a/b.png", b"x") == b"x"


def test_an_attached_poster_keeps_its_place_when_the_text_is_full_of_pictures() -> None:
    body = "".join(f'<img src="/u/{n}.png">' for n in range(8))
    link = '<li><a href="/lib/download.php?f={0}">{0}</a></li>'
    files = link.format("배치도.png") + link.format("모집 포스터.png")
    names = [i.source_url.rsplit("/", 1)[-1] for i in _read(body, files).images]
    assert names[:5] == ["0.png", "1.png", "2.png", "3.png", "4.png"] and len(names) == 6
    assert _read(body, files).images[-1].alt == "모집 포스터.png"
    assert len(_read(body).images) == 6


# ── 큰 그림 줄이기 ─────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["RGB", "L", "RGBA", "LA", "P"])
def test_a_big_png_is_shrunk_band_by_band(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    source = ImageChops.add(
        _poster((2600, 3000)), Image.linear_gradient("L").resize((2600, 3000)).convert("RGB")
    )
    image = source.quantize(64) if mode == "P" else source.convert(mode)
    if mode in {"RGBA", "LA"}:
        image.putalpha(Image.linear_gradient("L").resize(image.size))
    monkeypatch.setattr(image_prep, "MAX_PIXELS", 2_000_000)
    kept = fit_image(_bytes(image), 10)
    small = image_prep._shrink_big_png(_bytes(image))
    assert kept is None and small is not None and small.size == (1300, 1500)
    white = Image.new("RGBA", image.size, "white")
    white.alpha_composite(image.convert("RGBA"))
    apart = ImageChops.difference(small, white.convert("RGB").reduce(2))
    assert max(ImageStat.Stat(apart).mean) < 1.5


def test_a_poster_of_24_million_dots_is_kept() -> None:
    """53758번. 4167x5892 PNG라 4MB뿐인데도 버려졌다."""
    big = _bytes(_poster((4167, 5892)), compress_level=0)
    kept = fit_image(big, asset_reader.MAX_IMAGE_BYTES)
    assert kept is not None and len(split_poster(kept)) == 2
    with Image.open(io.BytesIO(kept)) as image:
        assert image.size[0] <= 1200 and image.size[1] / image.size[0] == pytest.approx(1.414, 0.01)
    assert fit_image(big[: len(big) // 2], 1000) is None
    assert asset_reader.MAX_IMAGE_DOWNLOAD_BYTES > 12_636_271  # 53784번 포스터의 크기


# ── 표지 고르기 ────────────────────────────────────────────────────


def _picker(tmp_path: Path, *pictures: tuple[str, Image.Image | None]):
    cache = SafeImageCache(tmp_path / "images")
    images = []
    for n, (alt, picture) in enumerate(pictures):
        url = f"https://www.kw.ac.kr/u/{n}.png"
        if picture is not None:
            cache.put(url, _bytes(picture))
        images.append(NoticeImage(id=str(n), source_url=url, alt=alt))
    picker = CoverPicker(cache, AllowlistedUrlGuard())
    return lambda choice=-1: [i.is_poster for i in picker.mark(images, choice)]


def test_the_cover_is_what_the_ai_chose_then_a_named_poster_then_one_that_looks_like_it(
    tmp_path: Path,
) -> None:
    mark = _picker(tmp_path, ("", _poster()), ("행사 포스터.png", _poster((1200, 900))))
    assert mark(0) == [True, False]
    assert mark() == [False, True]
    assert _picker(tmp_path / "b", ("", _document()), ("", _poster()))() == [False, True]
    # 본문을 통째로 옮긴 긴 대체 글에 포스터라는 말이 있어도 이름이 아니다
    long = "포스터를 보고 " * 20
    assert _picker(tmp_path / "c", ("", _poster()), (long, _document()))() == [True, False]


def test_documents_photos_banners_and_missing_pictures_never_become_covers(tmp_path: Path) -> None:
    mark = _picker(
        tmp_path,
        ("", _document()),
        ("포스터 제출 양식.png", _document()),
        ("", _photo((500, 700))),
        ("", _poster((1200, 390))),
        ("", _poster((60, 80))),
        ("모집 포스터.png", None),
    )
    assert mark() == [False] * 6
    assert picture_look(b"broken") is None
    assert not looks_like_poster(picture_look(_bytes(_photo((500, 700)))))


# ── 저장된 공지 고치기 ─────────────────────────────────────────────


@pytest.fixture
def world(config: AppConfig, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sync_service, "AI_REREAD_OLD_EDITION", True)
    container = AppContainer(config)
    clock, site, asked = [1_798_250_000.0], {}, []
    container.politeness._time_fn = lambda: clock[0]
    container.politeness._sleep_fn = lambda s: clock.__setitem__(0, clock[0] + s)

    def school(**kw) -> StreamFetchResult:
        asked.append(kw["url"])
        found = site.get(kw["url"])
        if found is None:
            return StreamFetchResult(status="broken", reason="http_404")
        if isinstance(found, StreamFetchResult):
            return found
        return StreamFetchResult(status="ok", content=found, content_type="text/html")

    monkeypatch.setattr(sync_service, "stream_validated_url", school)
    ai = container.sync_service._analyzer = FakeAI(backfilling=True)
    today = date.today().isoformat()
    item = RawNoticeListItem(
        notice_id="aicon-3619",
        source_board="aicon",
        board_label="인공지능융합대학",
        department="인공지능융합대학",
        college="인공지능융합대학",
        title="장학생 모집",
        source_url=URL,
        posted_at=today,
        updated_at=today,
    )
    container.sync_service.save_listed([item])

    def step(times: int = 1):
        for _ in range(times):
            clock[0] += 60
            container.sync_service.read_waiting(since="2020-01-01")
        return container.notice_repo.get_by_id("aicon-3619")

    return container, ai, site, asked, step


def _look_at_the_page_again(container: AppContainer) -> None:
    """원문부터 다시 받을 줄에 세운다."""
    container.notice_repo.read_again(["aicon-3619"])
    container.notice_repo.reread_pages(["aicon-3619"])


def test_a_picture_missed_before_is_found_by_reading_the_page_once_more(world) -> None:
    container, ai, site, asked, step = world
    site[URL] = _page("<p>신청 안내입니다</p>").encode()
    assert step(3).images == () and ai.images == [0]

    site[URL] = _page(f'<p>신청 안내입니다</p><img src="{_inline(_poster())}">').encode()
    _look_at_the_page_again(container)
    saved = step(3)
    assert [i.is_poster for i in saved.images] == [True] and ai.images == [0, 1]
    data, mime = container.sync_service.fetch_and_cache_image(saved.images[0].source_url)
    assert mime == "image/png" and data == _bytes(_poster())

    # 보관한 그림이 지워지면 원문에서 다시 꺼낸다
    container.sync_service.cached_image_file(saved.images[0].source_url)[0].unlink()
    assert container.sync_service.fetch_and_cache_image(saved.images[0].source_url)[0] == data
    assert asked[-1] == URL

    before = len(asked)
    step(4)
    assert len(asked) == before and len(ai.images) == 2


def test_a_poster_that_would_not_open_becomes_the_cover_without_asking_the_ai(world) -> None:
    container, ai, site, asked, step = world
    poster = "https://aicon.kw.ac.kr/u/big.png"
    site[URL] = _page('<p>신청 안내입니다</p><img src="/u/big.png">').encode()
    assert [i.is_poster for i in step(3).images] == [False]
    ai.backfilling = False
    ai.images.clear()
    site[poster] = _bytes(_poster())
    _look_at_the_page_again(container)
    assert [i.is_poster for i in step(2).images] == [True]
    assert ai.images == []


def test_a_scanned_pdf_does_not_keep_the_ai_from_the_poster(world) -> None:
    """53740, 53744, 53864번. 글자 없는 첨부 때문에 다시 읽기가 번번이 멈췄다."""
    container, ai, site, asked, step = world
    site[URL] = _page(
        '<p>신청 안내입니다</p><img src="/u/a.png">',
        '<li><a href="/lib/download.php?f=1">방법.pdf</a></li>',
    ).encode()
    site["https://aicon.kw.ac.kr/lib/download.php?f=1"] = b"%PDF-1.4 scan"
    site["https://aicon.kw.ac.kr/u/a.png"] = _bytes(_poster())
    ai.has_budget = False
    step()
    ai.images.clear()
    state = container.sync_service._get_sync_state("aicon-3619")
    state.assets_complete, state.asset_retries = False, 3
    state.next_attempt_at = "9999-12-31T00:00:00+00:00"
    container.notice_repo.save_sync_state(state)
    ai.has_budget = True
    _look_at_the_page_again(container)
    saved = step(3)
    assert ai.images and set(ai.images) == {1}
    assert [i.is_poster for i in saved.images] == [True]
    assert container.sync_service._get_sync_state("aicon-3619").ai_succeeded


def test_a_cover_that_was_blocked_once_is_looked_for_again(world) -> None:
    """한 번만 하는 다시 찾기라, 그림이 잠깐 막혔다고 끝내면 그 공지는 끝까지 표지가 없다."""
    container, ai, site, asked, step = world
    poster = "https://aicon.kw.ac.kr/u/big.png"
    site[URL] = _page('<p>신청 안내입니다</p><img src="/u/big.png">').encode()
    step(3)
    ai.backfilling = False
    ai.images.clear()
    busy = StreamFetchResult(status="broken", reason="http_502")
    site[poster] = busy
    _look_at_the_page_again(container)
    assert [i.is_poster for i in step(2).images] == [False]
    state = container.sync_service._get_sync_state("aicon-3619")
    assert state.needs_reread and state.last_error == "cover_incomplete"

    site[poster] = _bytes(_poster())
    state.next_attempt_at = ""
    container.notice_repo.save_sync_state(state)
    assert [i.is_poster for i in step(2).images] == [True]
    assert not container.sync_service._get_sync_state("aicon-3619").needs_reread
    assert ai.images == []


def test_a_very_wide_or_shredded_png_cannot_fill_the_memory(monkeypatch) -> None:
    monkeypatch.setattr(image_prep, "MAX_PIXELS", 1_000_000)
    opened: list[int] = []
    real = image_prep._png_file
    monkeypatch.setattr(image_prep, "_png_file", lambda *a: opened.append(len(a[2])) or real(*a))
    assert image_prep.card_image(_bytes(Image.new("RGB", (200_000, 90)))) is None
    assert opened == []
    assert image_prep.card_image(_bytes(Image.new("RGB", (2_000, 900), "navy"))) is not None
    assert max(opened) <= image_prep.MAX_PNG_BAND_BYTES + 6_001
