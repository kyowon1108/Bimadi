"""서버가 화면(stdout)과 logging에 남긴 마지막 줄들. 메모리에만 둔다."""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any, TextIO

from app.domain.metrics import Counter, Reading

KEEP = 200
MAX_LINE = 400
# uvicorn이 앱에 넘기지 않고 503을 줄 때 남기는 말. 우리 미들웨어는 이 요청을 볼 수 없다
UVICORN_SHED = "Exceeded concurrency limit."


class LogTail(logging.Handler):
    def __init__(self, redact: Callable[[str], str]) -> None:
        super().__init__(logging.WARNING)
        self._redact = redact
        self._lines: deque[dict[str, Any]] = deque(maxlen=KEEP)
        self._shed = 0
        self._shed_lock = threading.Lock()

    def attach(self) -> None:
        """서버를 켤 때 한 번. 원래 나가던 곳에는 그대로 나간다."""
        sys.stdout = _Tee(sys.stdout, self.feed)
        root = logging.getLogger()
        if not root.handlers:
            # 핸들러가 하나라도 붙으면 파이썬이 경고를 stderr로 내보내던 일을 그만둔다. 대신 한다
            usual = logging.StreamHandler()
            usual.setLevel(logging.WARNING)
            root.addHandler(usual)
        for name in ("", "uvicorn.error"):
            logging.getLogger(name).addHandler(self)

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message == UVICORN_SHED:
            with self._shed_lock:
                self._shed += 1
            return
        if record.name == "uvicorn.error" and record.exc_info:
            return  # 요청에서 난 예외는 ErrorLog가 이미 적었다
        self.feed(message, record.levelname)

    def feed(self, line: str, level: str = "INFO") -> None:
        text = self._redact(line.strip())[:MAX_LINE]
        if text:
            self._lines.append({"at": time.time(), "level": level, "text": text})

    def recent(self) -> list[dict[str, Any]]:
        return list(reversed(self._lines.copy()))

    def read(self) -> Reading:
        with self._shed_lock:
            shed, self._shed = self._shed, 0
        return Reading({Counter.SHED_BY_UVICORN: shed})


class _Tee:
    """쓰는 대로 원래 자리로 보내고, 한 줄이 끝나면 `feed`에도 준다."""

    def __init__(self, stream: TextIO, feed: Callable[[str], None]) -> None:
        self._stream = stream
        self._feed = feed
        self._half = threading.local()  # 스레드마다 쓰던 줄이 섞이지 않게 한다

    def write(self, text: str) -> int:
        *lines, rest = (getattr(self._half, "text", "") + text).split("\n")
        self._half.text = rest[-MAX_LINE:]
        for line in lines:
            self._feed(line)
        return self._stream.write(text)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)
