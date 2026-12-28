"""분마다 한 줄씩 적는 접속 기록. 숫자, 주소 틀, 화면 이름만 있다."""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from app.adapters.db.connection import SqliteManager
from app.domain.histogram import Histogram
from app.domain.metrics import DB_BOUNDS_MS, Level, Reading
from app.domain.slo import MIN_UP_SECONDS, Health
from app.domain.traffic import BOUNDS_MS, RouteTally, Traffic
from app.ports.traffic import TrafficRepository

_FIELDS = (
    "requests, ok, moved, refused, failed, files, visitors, peak, memory_mb, "
    "timings_json, routes_json, pages_json, up_seconds, route_timings_json, server_json"
)
_MARKS = ",".join("?" * 16)
KEEP_FROM_STEP = 10  # 이보다 짧은 묶음은 줄이 적어 다시 읽어도 가볍다
MAX_KEPT = 700
REST_AFTER_S = 0.004
ROWS_AT_ONCE = 1440  # 하루씩 끊어 DB를 오래 잡지 않는다

type _Row = tuple[Any, ...]


class SqliteTrafficRepository(TrafficRepository):
    def __init__(self, db: SqliteManager) -> None:
        self._db = db
        # 끝난 묶음. 풀어 두면 크므로 적는 모양 그대로 둔다
        self._kept: OrderedDict[tuple[int, int], _Row | None] = OrderedDict()

    def save(self, minutes: Mapping[int, Traffic], *, forget_before: int) -> None:
        with self._db.connection() as conn:
            for minute, tally in minutes.items():
                # 1분 안에 다시 켜졌으면 앞서 적은 것이 있다
                saved = conn.execute(
                    f"SELECT {_FIELDS} FROM traffic_minutes WHERE minute=?", (minute,)
                ).fetchone()
                whole = _from_row(saved) if saved else Traffic()
                whole.add(tally)
                conn.execute(
                    f"INSERT OR REPLACE INTO traffic_minutes (minute, {_FIELDS}) VALUES ({_MARKS})",
                    (minute, *_to_row(whole)),
                )
            conn.execute("DELETE FROM traffic_minutes WHERE minute<?", (forget_before,))

    def blocks(self, first: int, step: int, count: int, *, settled: int) -> dict[int, Traffic]:
        found: dict[int, Traffic] = {}
        missing = []
        for start in range(first, first + step * count, step):
            if (step, start) in self._kept:
                self._kept.move_to_end((step, start))
                if (row := self._kept[step, start]) is not None:
                    found[start] = _from_row(row)
            else:
                missing.append(start)
        at_once = max(ROWS_AT_ONCE // step, 1)
        since = time.perf_counter()
        for i in range(0, len(missing), at_once):
            part = missing[i : i + at_once]
            rows = self._read(part[0], part[-1] + step - 1)
            for start in part:
                tallies = [_from_row(rows[m]) for m in range(start, start + step) if m in rows]
                if tallies:
                    found[start] = _sum(tallies)
                if step >= KEEP_FROM_STEP and start + step <= settled:
                    self._keep((step, start), found.get(start))
                # 일한 만큼 쉰다. 14일을 한꺼번에 풀면 그동안 학생의 요청이 밀린다
                if (worked := time.perf_counter() - since) >= REST_AFTER_S:
                    time.sleep(worked)
                    since = time.perf_counter()
        return found

    def _keep(self, key: tuple[int, int], block: Traffic | None) -> None:
        self._kept[key] = _to_row(block) if block else None
        while len(self._kept) > MAX_KEPT:
            self._kept.popitem(last=False)

    def _read(self, first: int, last: int) -> dict[int, _Row]:
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT minute, {_FIELDS} FROM traffic_minutes WHERE minute BETWEEN ? AND ?",
                (first, last),
            ).fetchall()
        return {row[0]: tuple(row)[1:] for row in rows}

    def health(self, first: int, last: int) -> Health:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT (SELECT MIN(minute) FROM traffic_minutes) AS began, COUNT(*) AS seen, "
                "COALESCE(SUM(CASE WHEN up_seconds<? THEN 1.0 "
                "ELSE CAST(failed AS REAL) / MAX(requests, 1) END), 0) AS bad "
                "FROM traffic_minutes WHERE minute BETWEEN ? AND ?",
                (MIN_UP_SECONDS, first, last),
            ).fetchone()
        # 이 동안에 줄이 없어도 그 전에 기록이 있었으면 꺼져 있던 것이다
        if row["began"] is None or row["began"] > last:
            return Health(0, 0)
        minutes = last - max(row["began"], first) + 1
        return Health(minutes, row["bad"] + minutes - row["seen"])

    def hours(self, first: int) -> dict[int, tuple[int, float]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT minute/60 AS hour, SUM(requests), SUM(up_seconds) FROM traffic_minutes "
                "WHERE minute>=? GROUP BY hour",
                (first,),
            ).fetchall()
        return {row[0]: (row[1], row[2]) for row in rows}

    def visitors(self, first: int) -> int:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(visitors), 0) FROM traffic_minutes WHERE minute>=?", (first,)
            ).fetchone()
        return int(row[0])


def _sum(tallies: Iterable[Traffic]) -> Traffic:
    whole = Traffic()
    for tally in tallies:
        whole.add(tally)
    return whole


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _short(value: float) -> float:
    """소수 셋째 자리까지. 정수면 정수로 적어 줄을 짧게 한다."""
    rounded = round(value, 3)
    return int(rounded) if rounded == int(rounded) else rounded


def _to_row(tally: Traffic) -> _Row:
    server = tally.server
    return (
        tally.requests,
        *tally.statuses,
        tally.files,
        tally.visitors,
        tally.peak,
        round(tally.memory_mb, 1),
        _json(tally.timings.sparse()),
        # 앞 판이 읽는 모양이라 세 값만 둔다. 더한 것은 route_timings_json에 있다
        _json({k: [t.count, t.failed, _short(t.total_ms)] for k, t in tally.routes.items()}),
        _json(tally.pages),
        round(tally.up_seconds, 1),
        _json({k: [t.refused, t.timings.sparse()] for k, t in tally.routes.items()}),
        _json(
            {
                "c": {k: _short(v) for k, v in server.counters.items() if v},
                "g": {
                    k: [_short(v.peak), _short(v.mean)] if v.peak != v.mean else _short(v.peak)
                    for k, v in server.levels.items()
                },
                "t": {k: v.sparse() for k, v in server.timings.items()},
            }
        ),
    )


def _from_row(row: Sequence[Any]) -> Traffic:
    extra = json.loads(row[13])
    routes = {}
    for name, (count, failed, total_ms) in json.loads(row[10]).items():
        refused, timings = extra.get(name, (0, {}))
        routes[name] = RouteTally(
            count, failed, refused, total_ms, Histogram.from_sparse(BOUNDS_MS, timings)
        )
    server = json.loads(row[14])
    return Traffic(
        requests=row[0],
        statuses=list(row[1:5]),
        files=row[5],
        visitors=row[6],
        peak=row[7],
        memory_mb=row[8],
        timings=Histogram.from_sparse(BOUNDS_MS, json.loads(row[9])),
        routes=routes,
        pages=json.loads(row[11]),
        up_seconds=row[12],
        server=Reading(
            server.get("c", {}),
            {k: _level(v) for k, v in server.get("g", {}).items()},
            {k: Histogram.from_sparse(DB_BOUNDS_MS, v) for k, v in server.get("t", {}).items()},
        ),
    )


def _level(saved: float | list[float]) -> Level:
    return Level(*saved) if isinstance(saved, list) else Level.of(saved)
