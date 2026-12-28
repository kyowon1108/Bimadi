"""인용이 든 원문의 한 마디 전체를 보고, 그것만으로 `안 됨`이라고 해도 되는지 가른다.

막을 문구를 하나씩 적으면 새 문구가 나올 때마다 될 학생을 돌려보낸다. 그래서 거꾸로 한다.
아는 낱말로만 된 분명한 조건이고, 앞뒤에 같은 종류의 다른 값이 없을 때만 확실하다고 본다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection

# 뜻을 바꾸지 않는 말. 여기에 없는 말이 하나라도 남으면 확실하지 않다
_PLAIN = (
    r"광운대학교|광운대|본교|우리\s*(?:대학교?|학교)|재학생|재학|재적생|학생|현재|공고일|신청일|접수일|기준"
    r"|지원|신청|모집|참가|참여|선발|응모|대상자?|자격|요건|조건|사항|소속|중인|한정|한함|한해|한하여"
    r"|해당|전용|이상|20\d\d\s*(?:학년도|년도?)?|[12]\s*학기|인|자|만|에|의|은|는|이|가|로|을|를|및|와|과"
)
_ONLY = re.compile(r"만\s*(?:지원|신청|참가|참여|응모)?\s*(?:이|가)?\s*가능")
_BULLET = r"[\s\-–•·●○▪■□◆▶※*ㅇ]*(?:\(?\d{1,2}[.)]\s|[가-하][.)]\s|[①-⑳])?\s*"
# 마디를 가르는 곳. `2, 3학년`과 `1/2학년`은 한 마디라 학년 숫자 앞에서는 끊지 않는다
_EDGE = re.compile(
    r"[\n|;•※▶]|[,/·ㆍ・](?!\s*[1-6]\s*(?:[,/·ㆍ・~∼～–-]|학년))|(?<!\d)[,/·ㆍ・]"
    r"|(?<=[가-힣][가-힣)])\.(?=\s|$)"
)
# 가까이에 이런 말이 있으면 다른 사람도 받는다
_OPENS_TO_OTHERS = re.compile(
    r"도\s*(?:신청|지원|참여|참가|응모)?\s*(?:이|가)?\s*가능|무관|상관\s*없|누구나|그\s*외|제한\s*없"
    r"|타\s*(?:학|전)|(?<![가-힣])전\s*(?:학년|학과|체\s*학)"
)
_NEAR = 3  # 표의 칸이나 딸린 줄이 사이에 끼므로 앞뒤로 세 마디씩 본다


class PlainStatement:
    """원문에서 인용이 든 마디와 그 앞뒤 마디."""

    def __init__(self, source: str) -> None:
        self._source = source
        self._edges = [(0, 0), *(m.span() for m in _EDGE.finditer(source)), (len(source),) * 2]

    def is_sure(
        self,
        quote: str,
        *,
        extra: str,
        values: Collection[str],
        written: Callable[[str], Collection[str] | None],
    ) -> bool:
        """`written`은 글에 적힌 같은 종류의 값이다. `extra`는 이 조건에서 더 받는 낱말이다."""
        places = self._places(quote)
        return bool(places) and all(
            _says_only(said, extra)
            and set(written(said) or ()) == set(values)
            and all(self._adds_nothing(near, values, written) for near in around)
            for said, around in places
        )

    @staticmethod
    def _adds_nothing(
        near: str, values: Collection[str], written: Callable[[str], Collection[str] | None]
    ) -> bool:
        if not near:
            return True
        found = written(near)
        return found is not None and set(found) <= set(values) and not _OPENS_TO_OTHERS.search(near)

    def _places(self, quote: str) -> list[tuple[str, list[str]]]:
        words = r"\s*".join(re.escape(word) for word in quote.split())
        return [self._whole(m.start(), m.end()) for m in re.finditer(words, self._source)]

    def _whole(self, start: int, end: int) -> tuple[str, list[str]]:
        """인용이 걸친 마디를 끝까지 넓히고, 비어 있지 않은 앞뒤 마디를 붙인다."""
        left = max(i for i, (_, after) in enumerate(self._edges) if after <= start)
        right = min(i for i, (before, _) in enumerate(self._edges) if before >= end and i > left)
        said = self._source[self._edges[left][1] : self._edges[right][0]]
        return said, [*self._near(left, -1), *self._near(right, 1)]

    def _near(self, edge: int, step: int) -> list[str]:
        """비어 있지 않은 마디를 가까운 것부터."""
        found: list[str] = []
        while 0 < edge < len(self._edges) - 1 and len(found) < _NEAR:
            a, b = (edge + step, edge) if step < 0 else (edge, edge + step)
            piece = self._source[self._edges[a][1] : self._edges[b][0]]
            if re.sub(_BULLET, "", piece).strip():
                found.append(piece)
            edge += step
        return found


def _says_only(said: str, extra: str) -> bool:
    left = re.sub(rf"^{_BULLET}", "", said)
    left = _ONLY.sub(" ", left)
    left = re.sub(rf"{extra}|{_PLAIN}", " ", left)
    return not re.search(r"[0-9A-Za-z가-힣]", left)
