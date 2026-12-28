"""마감의 번호. 공지를 다시 읽을 때 옛 마감과 새 마감을 견줘 번호를 물려준다.

견주는 곳은 `carry_ids` 하나다. DB도 시계도 모른다. 이름과 때는 읽을 때마다 바뀌어도 번호는
그대로여서, 등록은 번호만 들면 된다.

남의 날에는 물려주지 않는다. 짝을 찾지 못한 옛 번호도 지우지 않고 마지막 모습으로 남긴다. 다음에
다시 읽히면 같은 번호를 돌려받는다.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from enum import StrEnum
from typing import Any

from app.domain.deadline_audience import Who, who_is_it_for
from app.domain.deadline_label import PLAIN_LABEL, short_deadline_label
from app.domain.notice import (
    ALIKE,
    DeadlineKind,
    DeadlineSpec,
    days_apart,
    end_of,
    plain_label,
)
from app.domain.plain_words import undot

_ROUND = re.compile(r"(\d+)\s*차")
_MOST_NAMES = 12  # 한 마감이 지녔던 이름과 때
_MOST_LOST = 40  # 한 공지에서 짝을 잃은 번호


class Fate(StrEnum):
    """다시 읽은 뒤 옛 마감 하나가 어떻게 되었나."""

    SAME = "same"
    RENAMED = "renamed"
    MOVED = "moved"
    SPLIT = "split"
    MERGED = "merged"
    KEPT = "kept"  # 원문은 그대로인데 이번 읽기에 없다
    GONE = "gone"  # 원문이 바뀌면서 없어졌다
    NEW = "new"


@dataclass(frozen=True, slots=True)
class Known:
    """번호를 받은 마감 하나의 마지막 모습."""

    id: str
    label: str
    kind: DeadlineKind
    ends_at: str
    who: tuple[str, ...] = ()
    quote: str = ""
    names: tuple[tuple[str, str], ...] = ()  # 앞서 지녔던 (이름, 때)
    lost: str = ""  # 지금 공지에 없으면 그 까닭(`Fate`)
    became: tuple[str, ...] = ()  # 나뉘거나 합쳐져서 된 번호
    was_asked: bool = False  # 지금은 행사로 읽히지만 전에는 신청 마감이었다

    @classmethod
    def of(cls, d: DeadlineSpec, was: Known | None = None) -> Known:
        names, who = was.names if was else (), Who.of(d.who)
        if was and not who.covers(Who.of(was.who)):
            # 이름과 때는 똑같은데 한 번은 단과대학이 적혀 있지 않았다. 다음에는 짐작하지 않는다
            who = Who(who.grades, who.is_few)
        if was and (was.label, was.ends_at) != (d.label, d.ends_at):
            names = (*names, (was.label, was.ends_at))[-_MOST_NAMES:]
        asked = bool(was) and not d.kind.is_actionable and was.kind.is_actionable | was.was_asked
        return cls(
            d.id, d.label, d.kind, d.ends_at, who.words, d.evidence_quote, names, was_asked=asked
        )

    @property
    def spec(self) -> DeadlineSpec:
        return DeadlineSpec(self.label, self.kind, self.ends_at, evidence_quote=self.quote)

    def had(self, label: str, ends_at: str) -> bool:
        said = undot(label), ends_at
        return any((undot(n), at) == said for n, at in ((self.label, self.ends_at), *self.names))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind.value,
            "ends_at": self.ends_at,
            "who": list(self.who),
            "quote": self.quote,
            "names": [list(n) for n in self.names],
            "lost": self.lost,
            "became": list(self.became),
            **({"was_asked": True} if self.was_asked else {}),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Known:
        return cls(
            str(raw["id"]),
            str(raw["label"]),
            DeadlineKind(raw["kind"]),
            str(raw["ends_at"]),
            tuple(raw.get("who", ())),
            str(raw.get("quote", "")),
            tuple((str(label), str(at)) for label, at in raw.get("names", ())),
            str(raw.get("lost", "")),
            tuple(raw.get("became", ())),
            bool(raw.get("was_asked", False)),
        )


@dataclass(frozen=True, slots=True)
class Ledger:
    """한 공지의 번호 장부. `links`는 마지막으로 견준 결과 (옛 번호, 새 번호, 어떻게)다."""

    known: tuple[Known, ...] = ()
    links: tuple[tuple[str, str, str], ...] = ()

    def before(self, last: Sequence[DeadlineSpec]) -> Ledger:
        """마지막으로 물려주기 전의 장부. `last`는 바로 앞 판의 마감이다."""
        ids = {d.id for d in last}
        born = {new for _, new, how in self.links if how == Fate.NEW}
        by_id = {k.id: k for k in self.known}
        back = []
        for d in last:
            k = by_id.get(d.id)
            names = [n for n in k.names if n != (d.label, d.ends_at)] if k else []
            back.append(replace(Known.of(d), names=tuple(names)))
        for k in self.known:
            if k.id in ids or k.id in born:
                continue
            if not k.lost and k.names:  # 이번에 돌아온 것이다. 그 앞의 모습으로 되돌린다
                (label, ends_at), names = k.names[-1], k.names[:-1]
                k = replace(k, label=label, ends_at=ends_at, names=names)
            back.append(k if k.lost else replace(k, lost=Fate.GONE.value))
        return Ledger(tuple(back))

    def follow(self, deadline_id: str) -> Known | None:
        """이 번호가 지금의 무엇인가. 합쳐졌으면 따라가고, 나뉘었거나 없어졌으면 마지막 모습이다."""
        by_id = {k.id: k for k in self.known}
        found = by_id.get(deadline_id)
        for _ in self.known:
            if found is None or found.lost != Fate.MERGED:
                break
            found = by_id.get(found.became[0], found)
        return found

    def has(self, deadline_id: str) -> bool:
        return any(k.id == deadline_id for k in self.known)

    def ever_had(self, deadline_id: str, label: str, ends_at: str) -> bool:
        """이 번호가 이 이름과 때였던 적이 있는가."""
        return any(k.had(label, ends_at) for k in self.known if k.id == deadline_id)

    def seen(self) -> list[DeadlineSpec]:
        """한 번이라도 읽힌 마감의 마지막 모습."""
        return [k.spec for k in self.known]

    def lost_deadlines(self) -> list[DeadlineSpec]:
        """지금 공지에는 없지만 등록한 사람이 있을 수 있는 마감. 마지막에 읽힌 때로 알린다."""
        return [k.spec for k in self.known if k.lost]

    def id_of(self, label: str, ends_at: str) -> str:
        """이 이름과 때를 지녔던 마감의 번호. 지금 것이 먼저다. 옛것이 둘 이상이면 모르는 것이다."""
        said = undot(label), ends_at
        now = [k.id for k in self.known if not k.lost and (undot(k.label), k.ends_at) == said]
        found = now[-1:] or [k.id for k in self.known if k.had(label, ends_at)]
        return found[0] if len(found) == 1 else ""

    def map_text(self, change: Any) -> Ledger:
        """장부의 글을 모두 고친다. 전화번호를 가리는 규칙이 늘었을 때 쓴다."""
        return replace(
            self,
            known=tuple(
                replace(
                    k,
                    label=change(k.label),
                    quote=change(k.quote),
                    names=tuple((change(n), at) for n, at in k.names),
                )
                for k in self.known
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "known": [k.to_dict() for k in self.known],
            "links": [list(link) for link in self.links],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Ledger:
        return cls(
            tuple(Known.from_dict(k) for k in raw.get("known", ())),
            tuple((str(a), str(b), str(how)) for a, b, how in raw.get("links", ())),
        )


def carry_ids(
    ledger: Ledger,
    now: Sequence[DeadlineSpec],
    *,
    same_text: bool,
    pairs: Mapping[str, int] | None = None,
) -> tuple[tuple[DeadlineSpec, ...], Ledger]:
    """새로 읽은 마감에 번호를 붙인다. `same_text`면 원문은 그대로이고 다시 읽기만 한 것이다.

    `pairs`는 사람이 정한 짝(번호, `now`의 차례)이다. -1이면 `now`에 없다.
    """
    given = {i: pairs[k.id] for i, k in enumerate(ledger.known) if pairs and k.id in pairs}
    # 갈린 날 가운데 하나가 이번 읽기에 빠졌어도, 전에 읽힌 것과 견주면 갈린 날인 줄 안다
    beside = (*now, *ledger.seen())
    days = [replace(d, id="", who=who_is_it_for(d, beside).words) for d in now]
    alone = _is_alone(k.kind for k in ledger.known if not k.lost) and _is_alone(
        d.kind for d in days
    )
    likely = sorted(
        (
            (strength, not k.lost, _likeness(k, d), -days_apart(k.ends_at, d.ends_at), -i, -j)
            for i, k in enumerate(ledger.known)
            for j, d in enumerate(days)
            if i not in given and j not in given.values()
            if (strength := _strength(k, d, alone, _is_only_then(k, d, ledger.known, days)))
        ),
        reverse=True,
    )
    taken = {i: j for i, j in given.items() if j >= 0}
    for *_, i, j in likely:
        if -i not in taken and -j not in taken.values():
            taken[-i] = -j
    used = {k.id for k in ledger.known}
    for i, j in taken.items():
        days[j] = replace(days[j], id=ledger.known[i].id)
    for j, d in enumerate(days):
        if not d.id:
            days[j] = replace(d, id=_new_id(d, used))
            used.add(days[j].id)

    links: list[tuple[str, str, str]] = []
    lost: list[Known] = []
    current = {d.id: Known.of(d) for d in days}
    for i, k in enumerate(ledger.known):
        if i in taken:
            d = days[taken[i]]
            current[d.id] = Known.of(d, k)
            links.append((k.id, d.id, _how(k, d)))
            continue
        fate, became = _became(k, days)
        if fate is None:
            # 전에 나뉘거나 합쳐진 것은 그 갈래가 남아 있는 한 그대로 둔다
            if any(b in current for b in k.became):
                fate, became = Fate(k.lost), k.became
            else:
                is_kept = same_text and k.lost != Fate.GONE
                fate, became = Fate.KEPT if is_kept else Fate.GONE, ()
        lost.append(replace(k, lost=fate.value, became=became))
        if not k.lost or fate.value != k.lost:
            links += [(k.id, b, fate.value) for b in became or ("",)]
    links += [("", d.id, Fate.NEW.value) for d in days if not ledger.has(d.id)]
    kept = tuple(lost[:_MOST_LOST])  # 방금 잃은 것이 앞에 있다
    return tuple(days), Ledger((*(current[d.id] for d in days), *kept), tuple(links))


def _how(k: Known, d: DeadlineSpec) -> str:
    if k.ends_at != d.ends_at:
        return Fate.MOVED.value
    return (Fate.SAME if k.label == d.label else Fate.RENAMED).value


def _new_id(d: DeadlineSpec, used: Iterable[str]) -> str:
    """처음 읽었을 때의 모습에서 만든다.

    차례로 1, 2, 3을 붙이면 지웠다 다시 만든 공지에서 옛 등록이 다른 마감을 가리킨다.
    """
    taken, born = set(used), "|".join((undot(d.label), d.kind.value, d.ends_at, *d.who))
    for n in range(len(taken) + 1):
        found = hashlib.sha256(f"{born}|{n}".encode()).hexdigest()[:8]
        if found not in taken:
            return found
    raise AssertionError("번호가 모자란다")


def _is_alone(kinds: Iterable[DeadlineKind]) -> bool:
    return sum(kind.is_actionable for kind in kinds) == 1


def _is_only_then(
    k: Known, d: DeadlineSpec, known: Sequence[Known], days: Sequence[DeadlineSpec]
) -> bool:
    """그때 끝나는 신청이나 서류가 앞에도 지금도 하나뿐인가. 이름과 갈래만 고쳐 적은 것이다.

    같은 때에 끝나는 신청과 서류가 따로 있던 공지에서는 어느 것이 남았는지 이름으로 가린다. 이름과
    갈래가 같은 마감이 다른 때에 있으면, 때를 잘못 읽었던 것이고 그쪽이 같은 마감이다.
    """
    if any(x is not d and x.kind == k.kind and _is_one_name(k, x) for x in days):
        return False
    then = [x.ends_at for x in known if x.kind.is_actionable and not x.lost]
    now = [x.ends_at for x in days if x.kind.is_actionable]
    return k.ends_at == d.ends_at and then.count(k.ends_at) == now.count(k.ends_at) == 1


def _is_one_name(k: Known, d: DeadlineSpec) -> bool:
    """이름이 같거나 줄인 이름이 같은가. 길어서 `신청`만 남은 이름끼리는 같다고 하지 않는다."""
    was, now = plain_label(k.label), plain_label(d.label)
    short = short_deadline_label(now, d.kind)
    is_cut = short == PLAIN_LABEL[d.kind] and len(now) > len(short) + 4
    return was == now or not is_cut and short == short_deadline_label(was, d.kind)


def _likeness(k: Known, d: DeadlineSpec) -> float:
    return SequenceMatcher(None, plain_label(k.label), plain_label(d.label)).ratio()


def _strength(k: Known, d: DeadlineSpec, alone: bool, only_then: bool) -> int:
    """같은 마감이라고 볼 까닭의 세기. 0이면 짝이 아니다.

    신청 마감이 앞뒤로 하나뿐이거나(`alone`), 그때 끝나는 것이 하나뿐이면(`only_then`) 이름과
    갈래가 달라져도 같은 마감이다.
    """
    mine, theirs = Who.of(k.who), Who.of(d.who)
    if (undot(k.label), k.ends_at) == (undot(d.label), d.ends_at):
        # 이번에는 근거에 단과대학이 빠졌을 수 있다. 둘 다 적혀 있는데 겹치지 않을 때만 남이다
        return 0 if mine.is_apart_from(theirs) else 6
    if not theirs.covers(mine) or _rounds_differ(k, d):
        return 0
    if end_of(k.ends_at) and not end_of(d.ends_at):
        return 0  # 이번에는 날을 읽지 못했다. 알던 날을 잃지 않는다
    one_name = _is_one_name(k, d)
    alike = one_name or _likeness(k, d) >= ALIKE
    both = k.kind.is_actionable == d.kind.is_actionable
    if k.ends_at == d.ends_at and (k.kind == d.kind or alike or only_then):
        return 5
    same_day = k.ends_at[:10] == d.ends_at[:10]
    if same_day and one_name:
        return 4
    if k.quote and k.quote == d.evidence_quote and alike and both:
        return 3
    if one_name:
        return 2
    if same_day and k.kind == d.kind:
        return 1
    return int(alone and both and k.kind.is_actionable)


def _rounds_differ(k: Known, d: DeadlineSpec) -> bool:
    """`1차 신청`을 `2차 신청`으로 고쳐 쓴 글이면 다른 마감이다.

    물려주면 1차를 끝냈다고 적은 학생이 2차도 끝낸 것이 된다.
    """
    was, now = (set(_ROUND.findall(label)) for label in (k.label, d.label))
    return bool(was and now) and was.isdisjoint(now)


def _became(k: Known, days: Sequence[DeadlineSpec]) -> tuple[Fate | None, tuple[str, ...]]:
    """짝을 찾지 못한 마감이 다른 마감에 합쳐졌거나 여럿으로 나뉘었는가."""
    mine = Who.of(k.who)
    if not k.kind.is_actionable:
        return None, ()
    for d in days:
        if d.kind.is_actionable and d.ends_at == k.ends_at and not _rounds_differ(k, d):
            theirs = Who.of(d.who)
            joined = bool(mine.colleges) and theirs.covers(mine)
            if joined or theirs.covers(mine) and _is_one_name(k, d):
                return Fate.MERGED, (d.id,)
    parts = [d for d in days if d.kind.is_actionable and Who.of(d.who).is_part_of(mine)]
    covered = {c for d in parts for c in Who.of(d.who).colleges}
    if len(parts) > 1 and mine.colleges and mine.colleges <= covered:
        return Fate.SPLIT, tuple(d.id for d in parts)
    return None, ()
