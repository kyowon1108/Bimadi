"""자동 완성. 덜 친 글자, 초성, 영문 자판으로 친 것도 이어 준다."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.search.hangul import from_keyboard, initials, is_initials, jamo
from app.domain.search.lexicon import Lexicon
from app.domain.search.normalizer import Normalizer


class SuggestKind(StrEnum):
    WORD = "word"
    DEPARTMENT = "department"
    QUESTION = "question"
    NOTICE = "notice"


@dataclass(frozen=True, slots=True)
class Suggestion:
    text: str
    kind: SuggestKind
    id: str = ""
    weight: float = 0.0

    def to_dict(self) -> dict[str, str]:
        out = {"text": self.text, "kind": self.kind.value}
        return {**out, "id": self.id} if self.id else out


@dataclass(frozen=True, slots=True)
class _Entry:
    what: Suggestion
    text: str
    keys: str
    tight_keys: str
    initials: str


@dataclass(frozen=True, slots=True)
class _Typed:
    """친 말을 낱자로 푼 것. 항목마다 다시 풀지 않게 한 번만 만든다."""

    keys: str
    tight_keys: str
    initials: str  # 초성만 쳤을 때만 있다

    @classmethod
    def read(cls, typed: str) -> _Typed:
        tight = typed.replace(" ", "")
        return cls(f" {jamo(typed)}", jamo(tight), tight if is_initials(tight) else "")


# 한 종류가 여덟 자리를 다 차지하지 않게 한다
_SHARE = {
    SuggestKind.WORD: 4,
    SuggestKind.DEPARTMENT: 3,
    SuggestKind.QUESTION: 3,
    SuggestKind.NOTICE: 3,
}
_ORDER = tuple(_SHARE)


class Suggester:
    def __init__(
        self, entries: Iterable[Suggestion], normalizer: Normalizer, lexicon: Lexicon
    ) -> None:
        self._normalizer = normalizer
        self._lexicon = lexicon
        self._entries = [self._entry(s) for s in entries]

    def _entry(self, what: Suggestion) -> _Entry:
        text = self._normalizer.text(what.text)
        tight = text.replace(" ", "")
        return _Entry(what, text, " " + jamo(text), jamo(tight), initials(tight))

    def suggest(
        self, query: str, kinds: Sequence[SuggestKind] = _ORDER, limit: int = 8
    ) -> list[Suggestion]:
        typed = self._normalizer.text(query)
        if not typed:
            return []
        ranked: dict[SuggestKind, list[tuple[int, float, int, Suggestion]]] = {k: [] for k in kinds}
        wanted = [_Typed.read(w) for w in self._readings(typed)]
        for entry in self._entries:
            if entry.what.kind not in ranked:
                continue
            place = min((self._place(entry, w) for w in wanted), default=9)
            if place < 9:
                row = (place, -entry.what.weight, len(entry.text), entry.what)
                ranked[entry.what.kind].append(row)
        for rows in ranked.values():
            rows.sort(key=lambda r: (*r[:3], r[3].text))
        return self._share_out({k: [r[3] for r in rows] for k, rows in ranked.items()}, limit)

    def _readings(self, typed: str) -> list[str]:
        """친 말, 줄임말의 본말, 한글 자판으로 읽은 말."""
        out = [typed]
        full = self._lexicon.full_name(typed)
        if full:
            out.append(self._normalizer.text(full))
        korean = from_keyboard(typed)
        if korean:
            out.append(korean)
        return out

    @staticmethod
    def _place(entry: _Entry, typed: _Typed) -> int:
        """0 맨 앞, 1 낱말 첫머리, 2 초성, 9 안 맞음. `장하`도 `장학`의 앞이다."""
        if typed.initials:
            return 2 if entry.initials.startswith(typed.initials) else 9
        if entry.tight_keys.startswith(typed.tight_keys):
            return 0
        return 1 if typed.keys in entry.keys else 9

    @staticmethod
    def _share_out(found: dict[SuggestKind, list[Suggestion]], limit: int) -> list[Suggestion]:
        """종류마다 몫만큼 고르고, 남은 자리는 앞의 종류부터 채운다."""
        chosen = {k: rows[: _SHARE[k]] for k, rows in found.items()}
        left = limit - sum(len(rows) for rows in chosen.values())
        for kind, rows in found.items():
            if left <= 0:
                break
            more = rows[len(chosen[kind]) :][:left]
            chosen[kind] = chosen[kind] + more
            left -= len(more)
        return [s for rows in chosen.values() for s in rows][:limit]
