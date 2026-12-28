"""답의 빈 날짜 자리를 지금 모인 공고에서 찾는다."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from app.adapters.db.repositories import SqliteNoticeRepository
from app.domain.next_date import HEADQUARTERS, NextDate, Unsure, next_date
from app.domain.notice import Notice
from app.domain.passing_lines import Refill

# 규칙만으로 읽었거나 아직 읽지 않은 공지에서는 채우지 않는다
UNREAD = frozenset({"rule", "pending", "link", "spam", "kw-campus"})


class NextDates:
    def __init__(self, notices: SqliteNoticeRepository) -> None:
        self._notices = notices

    def finder(self, today: date) -> Callable[[Refill], NextDate | Unsure | None]:
        """오늘 쓸 찾는 함수. 여러 답이 같은 공고를 보므로 한 번 찾은 것을 되풀이해 찾지 않는다."""
        ours = [n for n in self._notices.list_cards() if n.source_board == HEADQUARTERS]
        known: dict[object, NextDate | Unsure | None] = {}

        def find(refill: Refill) -> NextDate | Unsure | None:
            key = refill.rule, refill.after
            if key not in known:
                known[key] = next_date(refill.rule, refill.after, ours, today, self._source)
            return known[key]

        return find

    def _source(self, card: Notice) -> str:
        """AI나 고침이 첨부와 그림까지 다 읽은 공지의 원문. 아니면 빈 글자."""
        state = self._notices.get_sync_state(card.id)
        is_whole = (
            card.detail_fetched
            and card.analysis_source not in UNREAD
            and state is not None
            and state.assets_complete
            and not state.needs_reread
            and not state.last_error  # 학교가 고친 글을 못 읽어 옛 마감이 남았을 수 있다
        )
        full = self._notices.get_by_id(card.id) if is_whole else None
        return full.body_text if full else ""
