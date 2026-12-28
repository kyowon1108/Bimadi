"""열려 있는 공지 가운데 읽은 값이 이상한 것을 관리자에게 모아 준다."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from app.domain.journeys import JourneyBook
from app.domain.notice import Notice
from app.domain.notice_doubts import NoticeDoubts
from app.ports.repositories import NoticeRepository
from app.services.kept_fresh import KeptFresh


class NoticeReview:
    def __init__(
        self,
        notices: NoticeRepository,
        now: Callable[[], datetime],
        journeys: JourneyBook,
        troubles: Callable[[], Mapping[str, str]] = dict,
    ) -> None:
        self._troubles = troubles  # 공지마다 고침을 쓰지 못한 까닭
        self._notices = notices
        self._journeys = journeys
        self._now = now
        self._kept: KeptFresh[list[dict[str, Any]]] = KeptFresh("notice-review")

    def items(self) -> list[dict[str, Any]]:
        """본문까지 읽어야 해서 공지가 바뀌거나 날이 바뀌었을 때만 다시 만든다."""
        now = self._now()
        troubles = self._troubles()
        seen = self._notices.revision(), now.date(), frozenset(troubles.items())
        return self._kept.get(seen, lambda: self._read(now, troubles))

    def _read(self, now: datetime, troubles: Mapping[str, str]) -> list[dict[str, Any]]:
        opened = [
            n
            for n in self._notices.list_cards()
            if not n.is_ad and (not n.is_closed(now) or n.closed_with_a_day_left(now))
        ]
        found = []
        for card in sorted(opened, key=lambda n: n.posted_at, reverse=True):
            notice = self._notices.get_by_id(card.id)
            reasons = [*NoticeDoubts(notice, now).found(), *self._missed(notice)] if notice else []
            if card.id in troubles:
                reasons.insert(0, troubles[card.id])
            if reasons:
                found.append(
                    {
                        "id": card.id,
                        "title": card.title,
                        "department": card.department,
                        "posted_at": card.posted_at,
                        "reasons": reasons,
                    }
                )
        return found

    def _missed(self, notice: Notice) -> list[str]:
        """마감 이름이 바뀌면 가이드에서 날짜가 조용히 사라진다. 사라지기 전에 알린다.

        복학 공지의 `수강신청 기간(예정)`처럼 원문이 일정으로 적은 날은 이름을 알아본 것이다.
        """
        planned = [d.label for d in notice.deadlines if not d.kind.is_actionable]
        labels = [d.label for d in notice.actionable_deadlines()] + planned
        places = dict.fromkeys(self._journeys.misses(notice.title, labels))
        return [f"가이드가 날짜를 못 찾음: {', '.join(places)}"] if places else []
