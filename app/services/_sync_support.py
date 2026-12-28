"""동기화 스트리밍 HTTP 다운로드 및 상태 판별 보조 모듈."""

from __future__ import annotations

import functools
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.adapters.crawler.asset_reader import UnreadableAssetError
from app.adapters.crawler.politeness_gate import ASSET_GAP_S, PAGE_GAP_S, ServerPolitenessGate
from app.adapters.crawler.school_relay import RelayDown
from app.adapters.crawler.url_guard import AllowlistedUrlGuard, UnsafeUrlError

KST = ZoneInfo("Asia/Seoul")
STREAM_CHUNK_BYTES = 65536
POLITENESS_REASONS = frozenset({"interval", "daily_cap", "detail_cap", "cooldown"})


PERMANENT_ASSET_FAILURES = frozenset(
    {
        "unsafe_url",
        "http_404",
        "http_410",
        "content_length_exceeded",
        "stream_bytes_exceeded",
    }
)


@dataclass(slots=True)
class StreamFetchResult:
    """스트리밍 HTTP 다운로드 결과."""

    status: str  # ok | politeness | http_403 | broken
    content: bytes = b""
    content_type: str = ""
    reason: str = ""


def decode_html_bytes(content: bytes, content_type: str = "", fallback_enc: str = "utf-8") -> str:
    ctype = (content_type or "").lower()
    if "euc-kr" in ctype or "cp949" in ctype:
        return content.decode("cp949", errors="replace")
    for enc in (fallback_enc, "utf-8", "cp949"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def is_ai_analysis_source(source: str) -> bool:
    return source not in {"", "pending", "rule", "seed", "spam"}


def next_kst_day_start_utc_iso(now_utc: datetime) -> str:
    now_kst = now_utc.astimezone(KST)
    tomorrow_kst = (now_kst + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return tomorrow_kst.astimezone(UTC).isoformat(timespec="seconds")


def parse_iso_utc(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def acquire_politeness_slot(
    politeness: ServerPolitenessGate,
    server_key: str,
    *,
    asset: bool,
    detail: bool,
    bypass_interval: bool,
    wait_budget_s: float,
) -> tuple[bool, str]:
    # 짧은 간격은 한 글에 딸린 파일에만 쓴다. 쪽은 언제나 PAGE_GAP_S를 지킨다
    override = (ASSET_GAP_S if asset else PAGE_GAP_S) if bypass_interval else None
    if asset:
        wait_s = wait_budget_s
    else:
        wait_s = PAGE_GAP_S + 1.0 if (detail or bypass_interval) else 0.0
    try:
        return politeness.try_acquire(
            server_key,
            asset=asset,
            detail=detail,
            min_interval_override=override,
            max_wait_s=wait_s,
        )
    except TypeError:
        try:
            return politeness.try_acquire(
                server_key,
                asset=asset,
                min_interval_override=override,
                max_wait_s=wait_s,
            )
        except TypeError:
            return politeness.try_acquire(server_key, asset=asset, min_interval_override=override)


FetchListener = Callable[[str, str], None]
_fetch_listener: FetchListener | None = None


def listen_to_fetches(listener: FetchListener | None) -> None:
    """학교 서버에 물을 때마다 (서버, 결과)를 받는다. container.py가 한 번 잇는다."""
    global _fetch_listener
    _fetch_listener = listener


_transport: Callable[[], httpx.BaseTransport] | None = None


def send_through(transport: Callable[[], httpx.BaseTransport] | None) -> None:
    """학교로 가는 길을 바꾼다. None이면 이 컴퓨터에서 바로 나간다. container.py가 한 번 잇는다."""
    global _transport
    _transport = transport


def _told(fetch: Callable[..., StreamFetchResult]) -> Callable[..., StreamFetchResult]:
    @functools.wraps(fetch)
    def wrapped(**request: Any) -> StreamFetchResult:
        result = fetch(**request)
        asked = result.reason not in POLITENESS_REASONS and result.reason != "unsafe_url"
        if asked and _fetch_listener is not None:
            _fetch_listener(request["guard"].server_group(request["url"]), result.reason)
        return result

    return wrapped


_noted: set[tuple[str, bool]] = set()


def _note_freshness_headers(server: str, asset: bool, headers: httpx.Headers) -> None:
    """`바뀌었을 때만 보내 달라`고 물을 수 있는 서버인지 처음 한 번 기록에 남긴다."""
    if (server, asset) in _noted:
        return
    _noted.add((server, asset))
    has = [name for name in ("ETag", "Last-Modified") if name in headers]
    what = "파일" if asset else "글"
    print(f"[fetch] {server} {what}: {', '.join(has) or 'ETag, Last-Modified 없음'}", flush=True)


@_told
def stream_validated_url(
    *,
    url: str,
    guard: AllowlistedUrlGuard,
    politeness: ServerPolitenessGate | None,
    user_agent: str,
    asset: bool = False,
    detail: bool = False,
    max_bytes: int = 4 * 1024 * 1024,
    bypass_interval: bool = False,
    wait_budget_s: float = 4.0,
    max_redirects: int = 4,
    timeout_s: float = 12.0,
    page_url: str = "",
) -> StreamFetchResult:
    """Content-Length와 스트리밍 수신 바이트를 실시간 검사해 상한 초과 시 즉시 연결을 끊는다.

    `page_url`은 그 파일이 걸린 쪽이다. 이것이 없으면 빈 파일을 주는 학과 사이트가 열 곳쯤 있다.
    """
    try:
        safe_url = guard.validate(url, asset=asset)
    except (UnsafeUrlError, ValueError):
        return StreamFetchResult(status="broken", reason="unsafe_url")

    server_key = guard.server_group(safe_url)
    if politeness is not None:
        allowed, reason = acquire_politeness_slot(
            politeness,
            server_key,
            asset=asset,
            detail=detail,
            bypass_interval=bypass_interval,
            wait_budget_s=wait_budget_s,
        )
        if not allowed:
            kind = "politeness" if reason in POLITENESS_REASONS else "broken"
            return StreamFetchResult(status=kind, reason=reason)

    current = safe_url
    try:
        with httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=min(8.0, timeout_s)),
            http2=False,
            follow_redirects=False,
            headers={"User-Agent": user_agent, **({"Referer": page_url} if page_url else {})},
            transport=_transport() if _transport else None,
        ) as client:
            for _ in range(max_redirects):
                try:
                    with client.stream("GET", current) as resp:
                        code = resp.status_code
                        if code in {301, 302, 303, 307, 308}:
                            loc = resp.headers.get("location", "")
                            if not loc:
                                return StreamFetchResult(status="broken", reason="empty_redirect")
                            try:
                                joined = str(httpx.URL(current).join(loc))
                                current = guard.validate(joined, asset=asset)
                            except UnsafeUrlError:
                                return StreamFetchResult(status="broken", reason="unsafe_url")
                            except (httpx.InvalidURL, ValueError):
                                return StreamFetchResult(status="broken", reason="bad_redirect")
                            continue

                        if code in {403, 429}:
                            if politeness is not None:
                                politeness.record_block(server_key, hard=True)
                            st = "http_403" if code == 403 else "politeness"
                            return StreamFetchResult(status=st, reason=f"http_{code}")

                        if code >= 500:
                            if politeness is not None and not asset:
                                politeness.record_block(server_key, hard=False)
                            return StreamFetchResult(status="broken", reason=f"http_{code}")

                        if code != 200:
                            return StreamFetchResult(status="broken", reason=f"http_{code}")

                        cl_raw = (resp.headers.get("content-length") or "").strip()
                        if cl_raw:
                            try:
                                if int(cl_raw) > max_bytes:
                                    return StreamFetchResult(
                                        status="broken", reason="content_length_exceeded"
                                    )
                            except ValueError:
                                pass

                        _note_freshness_headers(server_key, asset, resp.headers)
                        ctype = resp.headers.get("content-type") or ""
                        buf = bytearray()
                        for chunk in resp.iter_bytes(chunk_size=STREAM_CHUNK_BYTES):
                            if not chunk:
                                continue
                            if len(buf) + len(chunk) > max_bytes:
                                del buf
                                return StreamFetchResult(
                                    status="broken", reason="stream_bytes_exceeded"
                                )
                            buf.extend(chunk)

                        if politeness is not None:
                            politeness.record_success(server_key)
                        data = bytes(buf)
                        del buf
                        return StreamFetchResult(
                            status="ok", content=data, content_type=ctype, reason="ok"
                        )
                except RelayDown as error:
                    print(f"[relay] 중계 서버 문제: {error}", flush=True)
                    return StreamFetchResult(status="broken", reason="relay")
                except (httpx.HTTPError, httpx.InvalidURL, ValueError):
                    if politeness is not None and not asset:
                        politeness.record_block(server_key, hard=False)
                    return StreamFetchResult(status="broken", reason="http_error")
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return StreamFetchResult(status="broken", reason="client_error")

    return StreamFetchResult(status="broken", reason="too_many_redirects")


@dataclass(slots=True)
class _InflightImageFetch:
    done: threading.Event = field(default_factory=threading.Event)
    result: tuple[bytes, str] | None = None
    error: BaseException | None = None


class ImageBusyError(UnreadableAssetError):
    """기다리는 요청이 이미 많다. 잠시 뒤 다시 부르면 된다."""


class ImageProxyThrottle:
    """이미지 프록시 동시성(2)·서버별 간격(1초)·동일 URL 병합·최대 대기(8초) 제어기."""

    def __init__(
        self,
        *,
        max_concurrency: int = 2,
        min_interval_s: float = 1.0,
        max_wait_s: float = 8.0,
        max_waiting: int = 16,
        monotonic_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.max_concurrency = max_concurrency
        self.min_interval_s = min_interval_s
        self.max_wait_s = max_wait_s
        self.max_waiting = max_waiting
        self._waiting = 0
        self._monotonic = monotonic_fn
        self._sleep = sleep_fn
        self._semaphore = threading.BoundedSemaphore(max_concurrency)
        self._inflight_lock = threading.Lock()
        self._inflight: dict[str, _InflightImageFetch] = {}
        self._server_lock = threading.Lock()
        self._next_server_ts: dict[str, float] = {}

    def reset(self) -> None:
        with self._server_lock:
            self._next_server_ts.clear()

    def run(
        self,
        *,
        url_key: str,
        server_key: str,
        fetch_fn: Callable[[float], tuple[bytes, str]],
    ) -> tuple[bytes, str]:
        with self._inflight_lock:
            if self._waiting >= self.max_waiting:
                raise ImageBusyError("이미지 요청이 많습니다.")
            self._waiting += 1
        try:
            return self._run(url_key=url_key, server_key=server_key, fetch_fn=fetch_fn)
        finally:
            with self._inflight_lock:
                self._waiting -= 1

    def _run(
        self,
        *,
        url_key: str,
        server_key: str,
        fetch_fn: Callable[[float], tuple[bytes, str]],
    ) -> tuple[bytes, str]:
        deadline = self._monotonic() + self.max_wait_s

        with self._inflight_lock:
            existing = self._inflight.get(url_key)
            if existing is not None:
                flight = existing
                is_leader = False
            else:
                flight = _InflightImageFetch()
                self._inflight[url_key] = flight
                is_leader = True

        if not is_leader:
            remaining = max(0.0, deadline - self._monotonic())
            if not flight.done.wait(timeout=remaining):
                raise UnreadableAssetError("이미지 대기 시간을 초과했습니다.")
            if flight.result is not None:
                return flight.result
            if flight.error is not None:
                raise UnreadableAssetError(str(flight.error))
            raise UnreadableAssetError("이미지를 불러올 수 없습니다.")

        try:
            remaining = max(0.0, deadline - self._monotonic())
            if not self._semaphore.acquire(timeout=remaining):
                err = UnreadableAssetError("이미지 대기 시간을 초과했습니다.")
                flight.error = err
                raise err
            try:
                with self._server_lock:
                    now = self._monotonic()
                    next_ts = max(now, self._next_server_ts.get(server_key, 0.0))
                    wait_s = next_ts - now
                    if now + wait_s > deadline:
                        err = UnreadableAssetError("이미지 대기 시간을 초과했습니다.")
                        flight.error = err
                        raise err
                    self._next_server_ts[server_key] = next_ts + self.min_interval_s

                if wait_s > 0:
                    self._sleep(wait_s)

                req_timeout = max(1.0, min(12.0, deadline - self._monotonic() + 2.0))
                res = fetch_fn(req_timeout)
                flight.result = res
                return res
            finally:
                self._semaphore.release()
        except BaseException as exc:
            if flight.error is None:
                flight.error = exc
            raise
        finally:
            with self._inflight_lock:
                self._inflight.pop(url_key, None)
            flight.done.set()


PROCESS_IMAGE_PROXY_THROTTLE = ImageProxyThrottle(
    max_concurrency=2,
    min_interval_s=1.0,
    max_wait_s=8.0,
)
