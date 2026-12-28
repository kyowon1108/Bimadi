"""비슷한 공지 찾기. 공지를 주제어와 제목 조각의 벡터로 바꿔 코사인 거리로 견준다."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence

from app.domain.notice import Notice

Vector = dict[str, float]
MIN_SCORE = 0.08
_WORD = re.compile(r"[가-힣A-Za-z]{2,}")
_HEAD = re.compile(r"^\s*(?:\[[^\]]{1,30}\]\s*)+")


def _features(notice: Notice) -> Counter[str]:
    found: Counter[str] = Counter({f"p:{notice.purpose.value}": 1.0})
    for topic in notice.topics:
        found[f"t:{topic.lower().replace(' ', '')}"] += 3.0
    words = _WORD.findall(_HEAD.sub("", notice.title).lower())
    for word in words + [t.lower() for t in notice.topics]:
        found[f"w:{word}"] += 1.0
        # 한국어는 붙여 쓰기가 제각각이라 두 글자 조각도 함께 본다
        for i in range(len(word) - 1):
            found[f"g:{word[i : i + 2]}"] += 0.4
    return found


class NoticeVectors:
    """공지 묶음 하나의 벡터. 어디에나 나오는 말(안내, 모집)은 저절로 가벼워진다."""

    def __init__(self, notices: Iterable[Notice]) -> None:
        raw = {n.id: _features(n) for n in notices}
        seen = Counter(key for features in raw.values() for key in features)
        total = len(raw)
        self._vectors: dict[str, Vector] = {}
        for notice_id, features in raw.items():
            weighted = {
                key: count * math.log((1 + total) / (1 + seen[key]) + 1)
                for key, count in features.items()
            }
            length = math.sqrt(sum(v * v for v in weighted.values())) or 1.0
            self._vectors[notice_id] = {k: v / length for k, v in weighted.items()}

    def nearest(
        self, liked: Sequence[str], candidates: Iterable[str], *, limit: int
    ) -> list[tuple[str, float]]:
        """liked 가운데 하나와라도 가까우면 고른다. 여러 관심사를 평균 내지 않는다."""
        targets = [self._vectors[i] for i in liked if i in self._vectors]
        scored = []
        for notice_id in candidates:
            vector = self._vectors.get(notice_id)
            if vector is None or notice_id in liked:
                continue
            score = max((_dot(t, vector) for t in targets), default=0.0)
            if score >= MIN_SCORE:
                scored.append((notice_id, score))
        scored.sort(key=lambda pair: -pair[1])
        return scored[:limit]


def _dot(a: Vector, b: Vector) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(value * b.get(key, 0.0) for key, value in a.items())


# 거의 모든 공지에 붙어 까닭이 되지 못하는 말
_PLAIN_TOPICS = frozenset(
    {"대학생", "학생", "재학생", "모집", "신청", "지원", "참가자", "선발", "안내", "광운대", "서울"}
)


def shared_interest(notice: Notice, saved: Iterable[Notice], rarity: Counter[str]) -> str:
    """찜한 공지와 함께 가진 주제어로 만든 짧은 까닭. `창업 관심`. 마땅한 말이 없으면 빈 글자."""
    liked = {t for n in saved for t in n.topics}
    common = [
        t for t in notice.topics if t in liked and 2 <= len(t) <= 6 and t not in _PLAIN_TOPICS
    ]
    return f"{min(common, key=lambda t: (rarity[t], len(t)))} 관심" if common else ""
