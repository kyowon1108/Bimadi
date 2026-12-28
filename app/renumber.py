"""틀리게 물려준 마감 번호를 앞 판에서 다시 물려준다. 그 공지 하나만 고친다.

보기: python -m app.renumber 53891
고치기: python -m app.renumber 53891 --pair 1a2b3c4d=2 --write
`번호=차례`는 옛 번호가 지금의 몇째 마감인지다. 0이면 지금 공지에 없다.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from app.adapters.db.connection import SqliteManager
from app.adapters.db.repositories import SqliteBookmarkRepository, SqliteNoticeRepository
from app.config import AppConfig


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.renumber")
    parser.add_argument("notice_id")
    parser.add_argument("--pair", action="append", default=[], metavar="번호=차례")
    parser.add_argument("--write", action="store_true")
    asked = parser.parse_args(argv)
    try:
        pairs = {old: int(at) - 1 for old, _, at in (p.partition("=") for p in asked.pair)}
    except ValueError:
        parser.error("--pair는 `번호=차례`로 적는다")
    db = SqliteManager(AppConfig.from_env().db_path)
    try:
        done = SqliteNoticeRepository(db).renumber(asked.notice_id, pairs, write=asked.write)
    except LookupError as error:
        print(error)
        return 1
    print("앞 판")
    for d in done.was:
        print(f"  {d.id}  {d.ends_at}  {d.label}")
    print("지금")
    for i, (d, again) in enumerate(zip(done.now, done.again, strict=True), 1):
        changed = "" if d.id == again.id else f"  ->  {again.id}"
        print(f"  {i}. {d.id}{changed}  {d.ends_at}  {d.label}")
    if not asked.write:
        return 0

    def had(deadline_id: str, label: str, ends_at: str) -> bool:
        """앞 판에서 고른 등록은 번호를 따라간다. 틀린 짝을 보고 고른 것은 이름으로 다시 찾는다."""
        return any(k.had(label, ends_at) for k in done.before.known if k.id == deadline_id)

    print(f"적었다. 번호를 뗀 찜 {SqliteBookmarkRepository(db).forget_ids(asked.notice_id, had)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
