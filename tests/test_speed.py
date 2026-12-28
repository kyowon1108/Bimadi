"""목록이 빨리 뜨는지. 다시 보내지 않기, 만든 것 다시 쓰기, 작은 표지."""

from __future__ import annotations

import gzip
import io
import random
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.adapters.ai import image_prep
from app.adapters.crawler.asset_reader import CARD_SUFFIX, OLD_CARD_SUFFIX, SafeImageCache
from app.adapters.db.connection import SqliteManager
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.api.app_factory import create_app
from app.api.replies import ReplyCache
from app.config import AppConfig
from app.domain.alerts import RULES, Signal
from app.domain.notice import CARD_EDITION
from app.domain.series import NameIndex, PastNotice, forecast, same_name
from app.services import kept_fresh
from app.services.kept_fresh import TURNS, KeptFresh, Turns
from app.services.operator_alerts import WHAT_TO_DO
from tests.support.pages import write_pages


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    static = write_pages(tmp_path / "static", html="<html><head></head><body></body></html>")
    (static / "_next/static/chunks").mkdir(parents=True)
    (static / "covers").mkdir()
    (static / "_next/static/chunks/a-1.js").write_text("1", "utf-8")
    (static / "covers/a.webp").write_bytes(b"x")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STATIC_DIR", str(static))
    return TestClient(create_app(AppConfig.from_env()))


def _wait(done) -> None:
    until = time.monotonic() + 5
    while not done() and time.monotonic() < until:
        time.sleep(0.01)
    assert done()


def test_unchanged_list_is_not_sent_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    for path in ("notices?purpose=all", "notices/sources", "notices/upcoming", "questions"):
        first = client.get(f"/api/v1/{path}")
        assert first.status_code == 200 and first.json() is not None
        assert first.headers["cache-control"] == "private, no-cache"
        again = client.get(f"/api/v1/{path}", headers={"if-none-match": first.headers["etag"]})
        assert again.status_code == 304 and not again.content
        plain = client.get(f"/api/v1/{path}", headers={"accept-encoding": "identity"})
        assert "content-encoding" not in plain.headers and plain.json() == first.json()


def test_built_files_are_kept_and_pages_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    assert "immutable" in client.get("/_next/static/chunks/a-1.js").headers["cache-control"]
    assert "max-age=86400" in client.get("/covers/a.webp").headers["cache-control"]
    assert client.get("/").headers["cache-control"] == "private, no-cache"


def test_replies_are_reused_per_key_and_old_ones_leave() -> None:
    made: list[int] = []

    def build() -> dict[str, int]:
        made.append(1)
        return {"n": len(made)}

    cache = ReplyCache(keep_s=60, limit=2)
    assert cache.get(lambda: "a", build) is cache.get(lambda: "a", build)
    for key in ("b", "c", "a"):
        cache.get(lambda key=key: key, build)
    assert len(made) == 4  # a는 밀려나 다시 만들었다
    short = ReplyCache(keep_s=0)
    assert short.get(lambda: "a", build) is not short.get(lambda: "a", build)


def test_reply_made_while_something_changed_is_not_kept() -> None:
    cache, saved = ReplyCache(), [False]

    def build_while_saving() -> dict[str, bool]:
        saved[0] = True
        return {"bookmarked": True}

    cache.get(lambda: saved[0], build_while_saving)
    saved[0] = False
    fresh = cache.get(lambda: saved[0], lambda: {"bookmarked": False})
    assert b"false" in gzip.decompress(fresh.packed)


def test_kept_value_answers_while_the_new_one_is_made() -> None:
    gate = threading.Event()
    kept: KeptFresh[str] = KeptFresh("시험", behind=True)
    assert kept.get(1, lambda: "옛것") == "옛것"
    assert kept.get(2, lambda: (gate.wait(5), "새것")[1]) == "옛것"
    assert kept.get(2, lambda: "부르면 안 된다") == "옛것"
    gate.set()
    _wait(lambda: kept.versioned(2, lambda: "")[1] == "새것")
    assert kept.versioned(2, lambda: "")[0] == 2


def test_kept_value_survives_a_failure_and_rests() -> None:
    kept: KeptFresh[str] = KeptFresh("시험", behind=True, rest_s=60)
    tried: list[int] = []

    def broken() -> str:
        tried.append(1)
        raise ValueError

    kept.get(1, lambda: "옛것")
    assert kept.get(2, broken) == "옛것"
    _wait(lambda: not kept._busy)
    assert kept.get(2, broken) == "옛것" and len(tried) == 1


def test_only_one_value_is_remade_at_a_time() -> None:
    """공지가 바뀌면 여럿을 함께 다시 만든다. 한꺼번에 돌면 그동안 온 요청이 밀린다."""
    busy, most, done = [0], [0], []

    def slow() -> str:
        busy[0] += 1
        most[0] = max(most[0], busy[0])
        time.sleep(0.03)
        busy[0] -= 1
        done.append(1)
        return "새것"

    several = [KeptFresh[str](f"시험 {n}", behind=True) for n in range(4)]
    for kept in several:
        kept.get(1, lambda: "옛것")
        assert kept.get(2, slow) == "옛것"
    _wait(lambda: len(done) == 4)
    assert most == [1]


def test_one_that_never_ends_does_not_keep_the_others_old(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """하나가 끝나지 않으면 홈, 검색, 가이드가 모두 옛 값이었고 서버를 다시 켜야 풀렸다."""
    turns = Turns(hung_s=0.1)
    monkeypatch.setattr(kept_fresh, "TURNS", turns)
    gate, started, busy, most = threading.Event(), [], [0], [0]
    hung: KeptFresh[str] = KeptFresh("멈춘 것", behind=True)
    others = [KeptFresh[str](f"다른 것 {n}", behind=True) for n in range(3)]

    def never() -> str:
        started.append(1)
        gate.wait(5)
        return "늦은 것"

    def quick() -> str:
        busy[0] += 1
        most[0] = max(most[0], busy[0])
        time.sleep(0.03)
        busy[0] -= 1
        return "새것"

    for kept in (hung, *others):
        kept.get(1, lambda: "옛것")
    hung.get(2, never)
    _wait(lambda: started == [1])
    for kept in others:
        assert kept.get(2, quick) == "옛것"
    for kept in others:
        _wait(lambda kept=kept: kept.get(2, quick) == "새것")
    assert most == [1]  # 앞의 것이 멈췄어도 나머지는 하나씩이다
    said = capsys.readouterr().out
    assert said.count("멈춘 것: 0.1초를 넘겨") == 1 and "threading.py:" in said

    # 멈춘 것은 공지가 또 바뀌어도 겹쳐 돌지 않고, 끝날 때까지 가장 오래 걸린 것으로 남는다
    assert [hung.get(key, never) for key in (3, 4, 5)] == ["옛것"] * 3 and started == [1]
    assert turns.longest_s() > 0.1
    gate.set()
    _wait(lambda: hung.get(2, never) == "늦은 것")
    _wait(lambda: turns.longest_s() == 0)


def test_a_failure_gives_the_turn_back() -> None:
    turns = Turns(hung_s=60)
    with pytest.raises(ValueError), turns.turn("깨진 것"):
        raise ValueError
    with turns.turn("다음 것"):
        assert turns.longest_s() >= 0
    assert turns.longest_s() == 0


def test_operator_hears_of_one_that_never_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    read = client.app.state.container.alerts._read  # type: ignore[attr-defined]
    rule = next(r for r in RULES if r.signal is Signal.REBUILD_S)
    assert rule.name in WHAT_TO_DO and not rule.breaches(read()[Signal.REBUILD_S])
    with TURNS.turn("시험"):
        later = time.monotonic() + rule.threshold + 5
        monkeypatch.setattr(kept_fresh, "time", SimpleNamespace(monotonic=lambda: later))
        assert rule.breaches(read()[Signal.REBUILD_S])


def test_name_index_agrees_with_comparing_every_pair() -> None:
    pick = random.Random(7)
    parts = [
        "운해",
        "재단",
        "국가",
        "근로",
        "교환",
        "학생",
        "조기졸업",
        "후기",
        "이공계",
        "aws",
        "가",
    ]
    names = sorted({"".join(pick.choices(parts, k=pick.randint(1, 4))) for _ in range(400)})
    index = NameIndex(names)
    for name in names:
        assert index.same(name) == {n for n in names if same_name(name, n)}, name


def test_forecast_of_thousands_is_quick() -> None:
    today, pick = date(2026, 12, 26), random.Random(3)
    letters = "가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허"
    names = ["".join(pick.choices(letters, k=7)) for _ in range(4000)]
    past = [
        PastNotice(
            f"{i}-{back}", f"{name} 모집", "", "", str(today - timedelta(days=365 * back - 9)), name
        )
        for i, name in enumerate(names)
        for back in (1, 2, 3)
    ]
    started = time.process_time()
    found = forecast(past, [(names[0] + " 모집", str(today))], today)
    assert time.process_time() - started < 6
    assert len(found) > 3900


def _picture(width: int, height: int, noisy: bool = False) -> bytes:
    image = Image.effect_noise((width, height), 90) if noisy else Image.new("L", (width, height))
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


def test_card_drops_what_the_card_never_shows() -> None:
    long = image_prep.card_image(_picture(1000, 5000))
    a4 = image_prep.card_image(_picture(1000, 1414))
    assert long and a4
    with Image.open(io.BytesIO(long)) as image:
        assert image.size == (480, 720)
    with Image.open(io.BytesIO(a4)) as image:
        assert image.size == (480, 679)


def test_old_card_is_used_until_the_new_one_is_made(tmp_path: Path) -> None:
    cache = SafeImageCache(tmp_path)
    url = "https://www.kw.ac.kr/a.jpg"
    cache.put(url, _picture(900, 1200))
    source = cache.file_for(url)
    assert source is not None
    old, new = (source[0].with_suffix(s) for s in (OLD_CARD_SUFFIX, CARD_SUFFIX))
    old.write_bytes(b"old")
    assert cache.card_for(url) == old
    assert cache.make_cards([url]) == 1 and cache.make_cards([url]) == 0
    assert cache.card_for(url) == new and not old.exists()
    assert CARD_SUFFIX.endswith(str(CARD_EDITION))


def test_cards_count_toward_the_limit_and_do_not_outlive_the_picture(tmp_path: Path) -> None:
    url, other = "https://www.kw.ac.kr/a.jpg", "https://www.kw.ac.kr/b.jpg"
    cache = SafeImageCache(tmp_path)
    cache.put(url, _picture(900, 1200, noisy=True))
    assert cache.make_cards([url, other]) == 1
    source = cache.file_for(url)
    assert source is not None
    card = source[0].with_suffix(CARD_SUFFIX)
    limit = source[0].stat().st_size + card.stat().st_size + 5000
    small = _picture(60, 60)
    tight = SafeImageCache(tmp_path, max_cache_bytes=limit - 4900)
    tight.put(other, small)
    assert tight.file_for(url) is None and not card.exists()
    card.write_bytes(b"lonely")
    cache.put(other, small)
    assert not card.exists()


def test_print_sized_cmyk_poster_can_be_kept() -> None:
    out = io.BytesIO()
    poster = Image.new("CMYK", (3307, 4677), (10, 80, 0, 0))
    poster.save(out, "JPEG", quality=60, progressive=True)
    small = image_prep.fit_image(out.getvalue(), len(out.getvalue()) - 1)
    assert small is not None
    with Image.open(io.BytesIO(small)) as image:
        assert image.mode == "RGB" and image.width == image_prep.KEEP_WIDTH


def test_past_forecast_notices_newly_read_facts(tmp_path: Path) -> None:
    db = SqliteManager(tmp_path / "a.db")
    db.initialize()
    repo = SqlitePastNoticeRepository(db)
    repo.add_all([("board", PastNotice("1", "운해재단 모집", "", "", "2025-12-30", "운해재단"))])
    before = repo.version()
    repo.set_facts("1", "100만원", "2026-01-05")
    assert repo.version() != before
