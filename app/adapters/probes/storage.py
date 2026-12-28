"""DB와 WAL 파일의 크기, 디스크에 남은 자리."""

from __future__ import annotations

import shutil
from pathlib import Path

from app.domain.metrics import Gauge, Level, Reading

MB = 1024 * 1024


class StorageProbe:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._wal_path = db_path.with_name(f"{db_path.name}-wal")

    def disk(self) -> tuple[int, int] | None:
        """(남은 바이트, 전체 바이트)."""
        try:
            seen = shutil.disk_usage(self._db_path.parent)
        except OSError:
            return None
        return seen.free, seen.total

    def read(self) -> Reading:
        levels = {}
        for name, path in ((Gauge.DB_MB, self._db_path), (Gauge.WAL_MB, self._wal_path)):
            try:
                levels[name] = Level.of(path.stat().st_size / MB)
            except OSError:  # 마지막 연결이 닫히면 WAL 파일은 사라진다
                levels[name] = Level.of(0.0)
        if (disk := self.disk()) and disk[1]:
            levels[Gauge.DISK_FREE] = Level.of(disk[0] / disk[1])
        return Reading(levels=levels)
