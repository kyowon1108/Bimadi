"""등록한 마감이 원문에서 바뀌었는가. 확실할 때만 바뀐 것으로 본다.

이름과 갈래가 그대로이고 때만 달라져야 같은 마감이 옮겨진 것이다. 글을 다시 읽어 날짜만 달라진 것은
원문이 바뀐 것이 아니다. 조금이라도 모르면 아무것도 하지 않는다. 거짓 알림은 마감을 놓치게 한다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from app.domain.notice import DeadlineSpec, Notice, has_ended
from app.domain.plain_words import undot
from app.domain.reminder import PushMessage

_ENDS_WITH_EURO = frozenset("036")  # 영, 삼, 육은 받침이 있어 `으로`다


Appears = Callable[[str, str], bool]  # 이 인용이 이 글에 있는가


@dataclass(frozen=True, slots=True)
class ReadDeadline:
    """어느 때에 읽어 둔 마감 하나. 이름은 화면에 보이는 대로 적는다(`·`은 쉼표)."""

    label: str
    kind: str
    ends_at: str


@dataclass(frozen=True, slots=True)
class Reading:
    """공지 하나를 다 읽은 때의 원문과 마감들."""

    notice_id: str
    content_hash: str
    images: tuple[str, ...]
    body: str
    files: str  # 첨부에서 읽은 글
    has_all_files: bool  # 첨부를 끝까지 읽었나
    edition: str  # 원문을 읽은 코드의 판
    deadlines: tuple[ReadDeadline, ...]

    @classmethod
    def of(cls, notice: Notice, edition: str = "", files: str | None = "") -> Reading:
        """`files`가 None이면 첨부를 다 읽지 못한 것이다. 앞부분만 적어 둔다."""
        return cls(
            notice.id,
            notice.content_hash,
            tuple(sorted(_path(i.source_url) for i in notice.images)),
            f"{notice.title}\n{notice.body_text}",
            "\n".join(a.extracted_preview for a in notice.attachments) if files is None else files,
            files is not None,
            edition,
            tuple(ReadDeadline(undot(d.label), d.kind.value, d.ends_at) for d in _asked(notice)),
        )


@dataclass(frozen=True, slots=True)
class DeadlineChange:
    """때가 달라진 마감."""

    notice_id: str
    name: str
    before: str
    after: str
    noticed_at: str  # 한국 시각 ISO
    is_real: bool = True  # 원문이 바뀌었다. 아니면 다시 읽어 달라진 것이라 알리지 않고 잇기만 한다


@dataclass(frozen=True, slots=True)
class MovedDeadline:
    """한 학생이 알고 있는 때와 지금."""

    label: str
    known: str
    now: str

    @property
    def text(self) -> str:
        """`마감이 1.9에서 1.7로 바뀌었어요`. 날이 같으면 시각을 견준다."""
        old, new = _written(self.known, self.now)
        particle = "으로" if _needs_euro(new) else "로"
        return f"마감이 {old}에서 {new}{particle} 바뀌었어요"


def message_of(moved: Sequence[MovedDeadline], notice_id: str, title: str) -> PushMessage:
    """한 공지에서 여럿이 바뀌었으면 한 알림에 묶는다. 태그가 같아 뒤의 것이 앞의 것을 덮는다."""
    if len(moved) == 1:
        body = moved[0].text
    else:
        lines = [f"{m.label} {' → '.join(_written(m.known, m.now))}" for m in moved]
        body = "\n".join([f"마감 {len(moved)}개가 바뀌었어요", *lines])
    return PushMessage(title, body, f"/notice/?id={notice_id}", f"moved-{notice_id}")


class MovedDeadlines:
    """원문에서 바뀐 마감의 표. 화면이 `(수정됨)`을 붙일 때 본다."""

    def __init__(self, changes: Iterable[DeadlineChange] = (), now: datetime | None = None) -> None:
        # 뒤의 것이 이긴다. 마감이 지나면 표시도 끝난다
        self._now = {
            (c.notice_id, c.name): c.after
            for c in changes
            if c.is_real and not (now and has_ended(c.after, now))
        }

    def has(self, notice_id: str, label: str, ends_at: str) -> bool:
        after = self._now.get((notice_id, undot(label)))
        return after is not None and same_moment(after, ends_at)


def moves_from(changes: Iterable[DeadlineChange], label: str, ends_at: str) -> list[DeadlineChange]:
    """이 마감이 그날 뒤로 옮겨 간 차례. 그날로 돌아왔으면 그 앞의 것은 없던 일이다."""
    moves: list[DeadlineChange] = []
    for c in changes:
        if c.name == undot(label) and same_moment(c.before, moves[-1].after if moves else ends_at):
            moves = [] if same_moment(c.after, ends_at) else [*moves, c]
    return moves


def days_of(notice: Notice) -> dict[str, str]:
    """마감 이름마다 지금의 때. 같은 이름이 둘이면 어느 것인지 몰라 뺀다."""
    names = [undot(d.label) for d in _asked(notice)]
    return {undot(d.label): d.ends_at for d in _asked(notice) if names.count(undot(d.label)) == 1}


def changes_between(
    before: Reading, now: Reading, notice: Notice, noticed_at: str, appears: Appears
) -> list[DeadlineChange]:
    """앞서 읽은 때와 견줘 때만 달라진 마감.

    같은 이름이 둘이거나, 하나라도 새로 생기거나 사라졌거나, 갈래가 달라졌으면 어느 것이 옮겨 갔는지
    몰라 그 공지에서는 아무것도 바뀌지 않은 것으로 본다.
    """
    olds, news = ({(d.label, d.kind): d.ends_at for d in r.deadlines} for r in (before, now))
    olds = _by_new_names(olds, news)
    names = {label for label, _ in news}
    if olds.keys() != news.keys() or {len(before.deadlines), len(now.deadlines)} != {len(names)}:
        return []
    # 읽는 코드가 바뀌면 원문이 그대로여도 글이 달라진다
    is_new_text = before.edition == now.edition and before.content_hash != now.content_hash
    specs = {undot(d.label): d for d in _asked(notice)}

    def is_newly_written(d: DeadlineSpec) -> bool:
        """새 날의 근거가 이번에 생긴 글인가. 옛글에도 있던 말이면 다른 날을 고른 것뿐이다."""
        quote = d.evidence_quote
        if d.from_image:  # 어느 그림에서 읽었는지 모른다. 포스터가 모두 새 그림일 때만 믿는다
            posters = {_path(i.source_url) for i in notice.images if i.is_poster}
            shown = posters or set(now.images)
            return bool(shown) and shown.isdisjoint(before.images)
        if not quote or appears(quote, before.body) or appears(quote, before.files):
            return False
        # 앞서 첨부를 다 읽지 못했으면 그때도 있던 말인지 알 수 없다
        return appears(quote, now.body) or (before.has_all_files and appears(quote, now.files))

    return [
        DeadlineChange(
            notice.id, name, was, ends_at, noticed_at, is_new_text and is_newly_written(specs[name])
        )
        for (name, kind), ends_at in news.items()
        if not same_moment(was := olds[name, kind], ends_at)
    ]


_Days = dict[tuple[str, str], str]  # (이름, 갈래)마다 때


def _by_new_names(olds: _Days, news: _Days) -> _Days:
    """`신청`이 `공과대 2~4학년 신청`으로 자세해진 것은 같은 마감이다. 갈래와 때가 같아야 잇는다."""
    fresh = [key for key in news if key not in olds]
    names: dict[tuple[str, str], tuple[str, str]] = {}
    for key in (k for k in olds if k not in news):
        same = [n for n in fresh if n[1] == key[1] and same_moment(olds[key], news[n])]
        if len(same) != 1 or same[0] in names.values():
            return olds
        names[key] = same[0]
    return {names.get(key, key): ends_at for key, ends_at in olds.items()}


def same_moment(one: str, other: str) -> bool:
    """같은 마감인가. 날만 있던 것에 시각이 붙었거나, 0시를 앞날 24시로 적은 것은 같다."""
    (day, clock), (other_day, other_clock) = _split(one), _split(other)
    return day == other_day and (not clock or not other_clock or clock == other_clock)


def _split(ends_at: str) -> tuple[str, str]:
    """마지막 날과 시각. 날만 적혔으면 시각은 빈 글자, 0시와 23:59는 그날의 24:00이다."""
    day, clock = ends_at[:10], ends_at[11:16]
    if clock == "00:00":
        return (date.fromisoformat(day) - timedelta(days=1)).isoformat(), "24:00"
    return day, "24:00" if clock == "23:59" else clock


def _asked(notice: Notice) -> Sequence[DeadlineSpec]:
    return [d for d in notice.settled_deadlines() if d.kind.is_actionable and d.ends_at]


def _written(before: str, after: str) -> tuple[str, str]:
    (day, clock), (new_day, new_clock) = _split(before), _split(after)
    if day == new_day:
        return f"{_short(day)} {clock}", new_clock
    if day[:4] != new_day[:4] and day[5:] == new_day[5:]:  # 연도를 잘못 적었다가 고쳤다
        return f"{day[:4]}.{_short(day)}", f"{new_day[:4]}.{_short(new_day)}"
    return _short(day), _short(new_day)


def _path(url: str) -> str:
    """주소가 `http`에서 `https`로 바뀐 것은 새 그림이 아니다."""
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}"


def _short(day: str) -> str:
    return f"{int(day[5:7])}.{int(day[8:10])}"


def _needs_euro(shown: str) -> bool:
    """`1.7로`, `1.10으로`, `15:00로`, `15:30으로`."""
    if ":" in shown:
        return not shown.endswith(":00")
    return shown[-1] in _ENDS_WITH_EURO
