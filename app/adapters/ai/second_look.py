"""첫 답에 빠진 줄과 코드가 버린 값만 모아 한 번 더 묻고, 두 답을 합친다.

두 번째 답만 따로 믿지 않는다. 합친 답을 처음부터 다시 원문과 견준다.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from typing import Any

from app.adapters.ai.grounding import quote_appears_in_text
from app.domain.unsaid_lines import unsaid_lines
from app.ports.gateways import AnalysisResult

Payload = dict[str, Any]
NOTHING = "(없음)"
_ARRAYS = ("conditions", "details", "duties", "deadlines")
_ANSWERED = ("programs", *_ARRAYS, "benefit_text", "apply_method")
_TOLD = {
    "text",
    "role",
    "program",
    "slot",
    "label",
    "kind",
    "starts_at",
    "ends_at",
    "name",
    "benefit_text",
    "open_to",
}


class SecondLook:
    """첫 답 하나를 원문과 견줘 다시 물을 것을 정하고, 돌아온 답을 합친다.

    `seen`은 첫 답이 대조를 통과한 뒤의 값이다. 학생에게 보이는 말은 이것뿐이다.
    """

    def __init__(self, first: Payload, seen: AnalysisResult, source_text: str) -> None:
        self._first = first
        self._source_text = source_text
        # 학생이 지킬 기한이 있으면 알림이라고 답했어도 믿지 않는다
        self._just_to_know = first.get("intent") in ("know", "news") and not any(
            d.kind.is_actionable for d in seen.deadlines
        )
        self._rejected = [
            {"칸": key, "text": _said(key, item), "quote": str(item.get("quote") or "")[:200]}
            for key in ("conditions", "details", "duties")
            for item in _items(first, key)
            if _said(key, item) not in {found.text for found in getattr(seen.eligibility, key)}
        ]
        self.lines = unsaid_lines(source_text, _shown(seen), _quotes(seen))

    @property
    def is_needed(self) -> bool:
        """빠지면 신청을 못 하는 말이 빠졌거나 버린 값이 있을 때만 묻는다. 숫자만으론 안 묻는다.

        알아 두기만 하면 되는 공지는 일부러 짧게 읽은 것이라 묻지 않는다.
        """
        if self._just_to_know:
            return False
        return bool(self._rejected) or any(line.is_vital for line in self.lines)

    def question(self) -> str:
        told = json.dumps(_brief(self._first), ensure_ascii=False)
        unsaid = "\n".join(
            f"{n}. {line.text}"
            + (f"  [답에 없는 말: {', '.join(line.words)}]" if line.words else "")
            for n, line in enumerate(self.lines, start=1)
        )
        thrown = json.dumps(self._rejected, ensure_ascii=False) if self._rejected else ""
        return (
            f"<answer>\n{told}\n</answer>\n<unsaid>\n{unsaid or NOTHING}\n</unsaid>\n"
            f"<rejected>\n{thrown or NOTHING}\n</rejected>"
        )

    def unanswered(self, second: Payload) -> tuple[str, ...]:
        """빠지면 안 되는 말이 든 줄 가운데 답도 까닭도 돌아오지 않은 것. 사람이 원문을 본다."""
        answered = {
            item.get("number") for key in (*_ARRAYS, "nothing") for item in _items(second, key)
        }
        return tuple(
            line.text[:80]
            for n, line in enumerate(self.lines, start=1)
            if line.is_vital and n not in answered
        )[:5]

    def merged(self, second: Payload, settle: Callable[[Payload], AnalysisResult]) -> Payload:
        """두 답을 합친다. 고쳐 온 말이 혼자서도 대조를 통과할 때만 옛말의 자리에 넣는다."""
        fixes: dict[str, list[tuple[str, dict]]] = {}
        both = copy.deepcopy(self._first)
        known = {key: {_name(key, item) for item in _items(both, key)} for key in _ARRAYS}
        old_words = {_said(key, item) for key in _ARRAYS for item in _items(both, key)}
        added: dict[str, list[dict]] = {key: [] for key in _ARRAYS}
        for key in _ARRAYS:
            for item in _items(second, key):
                old = " ".join(str(item.get("replaces") or "").split())
                if _name(key, item) in known[key]:
                    continue
                if old not in old_words:
                    added[key].append(item)
                elif self._passes_alone(key, item, settle):
                    fixes.setdefault(old, []).append((key, item))
        for key in _ARRAYS:
            kept: list[dict] = []
            for item in _items(both, key):
                fixed = fixes.get(_said(key, item))
                kept += [new for k, new in fixed if k == key] if fixed else [item]
            moved = [
                new
                for old, news in fixes.items()
                for k, new in news
                if k == key and old not in {_said(key, item) for item in _items(both, key)}
            ]
            both[key] = [*kept, *moved, *added[key]]
        return copy.deepcopy(both)

    def _passes_alone(
        self, key: str, item: dict, settle: Callable[[Payload], AnalysisResult]
    ) -> bool:
        alone = {**self._first, **{k: [] for k in _ARRAYS}, key: [item]}
        result = settle(copy.deepcopy(alone))
        if key == "deadlines":
            # 마감은 날짜만 맞아도 통과한다. 옛 이름을 지우려면 근거도 원문에 있어야 한다
            quote = str(item.get("evidence_quote") or "")
            written = quote_appears_in_text(quote, self._source_text)
            day = str(item.get("ends_at"))[:10]
            return (written or item.get("source") == "image") and any(
                d.ends_at[:10] == day for d in result.deadlines
            )
        return any(found.text == _said(key, item) for found in getattr(result.eligibility, key))


def _shown(seen: AnalysisResult) -> list[str]:
    who = seen.eligibility
    return [
        *(f"{c.text} {c.program}" for c in who.conditions),
        *(f"{d.text} {d.program}" for d in who.details),
        *(d.text for d in who.duties),
        *(f"{d.label} {d.starts_at or ''} {d.ends_at}" for d in seen.deadlines),
        *(f"{p.name} {p.benefit_text} {p.open_to}" for p in who.programs),
        seen.benefit_text,
        seen.apply_method,
        seen.summary,
    ]


def _quotes(seen: AnalysisResult) -> list[str]:
    who = seen.eligibility
    return [
        *(item.quote for item in (*who.conditions, *who.details, *who.duties)),
        *(d.evidence_quote for d in seen.deadlines),
    ]


def _brief(first: Payload) -> Payload:
    """근거를 뺀 첫 답. 무엇을 이미 담았는지만 알면 된다."""

    def slim(value: Any) -> Any:
        if not isinstance(value, list):
            return value
        return [{k: v for k, v in item.items() if k in _TOLD and v} for item in value]

    return {key: slim(first[key]) for key in _ANSWERED if key in first}


def _items(payload: Payload, key: str) -> list[dict]:
    return [item for item in payload.get(key) or () if isinstance(item, dict)]


def _said(key: str, item: dict) -> str:
    return " ".join(str(item.get("label" if key == "deadlines" else "text") or "").split())


def _name(key: str, item: dict) -> tuple[str, ...]:
    """같은 말인지 가르는 이름."""
    if key == "deadlines":
        return _said(key, item), str(item.get("ends_at") or "")
    return _said(key, item), *(str(item.get(k) or "") for k in ("role", "slot", "program"))
