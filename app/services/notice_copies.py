"""여러 게시판에 옮겨 올린 같은 공지를 서로 알아본다."""

from __future__ import annotations

import threading
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, replace

from app.domain.deadline_change import DeadlineChange, moves_from, same_moment
from app.domain.ranking import NoticeDeduplicator
from app.domain.student import BookmarkItem, PickedDeadline
from app.ports.repositories import NoticeRepository


@dataclass(frozen=True, slots=True)
class _Group:
    best: str
    ids: frozenset[str]


class NoticeCopies:
    """목록에서 한 장으로 합치는 공지는 찜할 때도 하나로 본다."""

    def __init__(
        self,
        notices: NoticeRepository,
        changes_of: Callable[[Collection[str]], Sequence[DeadlineChange]] = lambda _: (),
    ) -> None:
        """`changes_of`는 이 공지들에서 바뀐 마감을 먼저 알아챈 것부터 준다."""
        self._notices = notices
        self._changes_of = changes_of
        self._merger = NoticeDeduplicator()
        self._lock = threading.Lock()
        self._cache: tuple[object, dict[str, _Group]] | None = None

    def of(self, notice_id: str) -> frozenset[str]:
        """자신을 포함한 사본들의 번호."""
        group = self._groups().get(notice_id)
        return group.ids if group else frozenset({notice_id})

    def others(self, notice_ids: Iterable[str]) -> dict[str, list[str]]:
        """공지마다 자신을 뺀 사본들의 번호. 여럿을 한 번에 묻는다."""
        groups = self._groups()
        return {uid: sorted(groups[uid].ids - {uid}) if uid in groups else [] for uid in notice_ids}

    def best(self, notice_id: str) -> str:
        """사본 가운데 목록이 앞에 세우는 것. 마감을 아는 글이 먼저다."""
        group = self._groups().get(notice_id)
        return group.best if group else notice_id

    def spread(self, saved: Iterable[BookmarkItem]) -> dict[str, BookmarkItem]:
        """찜한 공지의 모든 사본에서 그 찜을 찾을 수 있게 편다."""
        groups = self._groups()
        out: dict[str, BookmarkItem] = {}
        for bm in self.once(saved):
            group = groups.get(bm.notice_id)
            out.update(dict.fromkeys(group.ids if group else (bm.notice_id,), bm))
        return out

    def once(self, saved: Iterable[BookmarkItem]) -> list[BookmarkItem]:
        """사본을 따로 찜했으면 하나로 합친다. 등록한 것, 신청한 것이 앞에 선다."""
        groups = self._groups()
        same: dict[str, list[BookmarkItem]] = {}
        for bm in saved:
            group = groups.get(bm.notice_id)
            same.setdefault(group.best if group else bm.notice_id, []).append(bm)
        return [self.join(found) for found in same.values()]

    def join(self, saved: Sequence[BookmarkItem]) -> BookmarkItem:
        """같은 공지의 찜 여럿을 하나로. 어느 쪽에서 등록하거나 끝냈든 남긴다."""
        if len(saved) == 1:
            return saved[0]
        first = max(saved, key=lambda b: (b.is_registered, bool(b.applied_at)))
        done: dict[tuple[str, str], str] = {}
        ids: dict[tuple[str, str], str] = {}
        for pick in self._on_one_day(saved):
            known = done.get((pick.label, pick.ends_at), "")
            done[pick.label, pick.ends_at] = min(
                (at for at in (known, pick.done_at) if at), default=""
            )
            ids[pick.label, pick.ends_at] = ids.get((pick.label, pick.ends_at)) or pick.deadline_id
        if done:
            joined = first.with_picks(
                PickedDeadline(*what, at, ids[what]) for what, at in done.items()
            )
        else:
            joined = replace(
                first, applied_at=min((b.applied_at for b in saved if b.applied_at), default="")
            )
        return replace(joined, created_at=min(b.created_at for b in saved))

    def _on_one_day(self, saved: Sequence[BookmarkItem]) -> list[PickedDeadline]:
        """한쪽만 새 날로 옮겨 적힌 마감을 새 날로 맞춘다. 다른 쪽에 적힌 것으로만 맞춘다.

        둘 다 옛 날이면 그대로 둔다. 여기서 옮기면 바뀐 것을 알릴 수 없다.
        """
        picks = [p for b in saved for p in b.picks]
        if len({(p.label, p.ends_at) for p in picks}) < 2:
            return picks
        changes = self._changes_of({b.notice_id for b in saved})

        def latest(pick: PickedDeadline) -> str:
            held = [p.ends_at for p in picks if p.label == pick.label]
            later = reversed(moves_from(changes, pick.label, pick.ends_at))
            return next((d for m in later for d in held if same_moment(m.after, d)), pick.ends_at)

        return [replace(p, ends_at=latest(p)) for p in picks]

    def _groups(self) -> dict[str, _Group]:
        with self._lock:
            revision = self._notices.revision()
            if self._cache is None or self._cache[0] != revision:
                merged = self._merger.merge([n for n in self._notices.list_cards() if not n.is_ad])
                groups: dict[str, _Group] = {}
                for notice in merged:
                    if notice.merged_sources:
                        ids = {notice.id, *(s.notice_id for s in notice.merged_sources)}
                        groups.update(dict.fromkeys(ids, _Group(notice.id, frozenset(ids))))
                self._cache = (revision, groups)
            return self._cache[1]
