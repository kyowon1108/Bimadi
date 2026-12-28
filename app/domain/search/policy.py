"""검색 결과에서 어느 자리까지 보일지, 어떤 차례로 세울지 정하는 정책."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.domain.search.index import Match, Place


@dataclass(frozen=True, slots=True)
class FilteredMatches:
    """정책을 거친 결과. `matches`는 보이는 차례로 정렬돼 있다."""

    matches: dict[str, Match]
    places: dict[str, Place]
    title_ids: frozenset[str]
    in_conditions_only: bool


class MatchPolicy:
    """엔진이 넘긴 결과를 하나도 버리지 않고 차례를 세운다.

    차례는 친 말이 그대로 든 제목(`AS_TYPED`), 같은 뜻의 말이 든 제목이나 주제어(`UP_FRONT`),
    조건(`IN_CONDITIONS`), 본문에 두 번 이상(`IN_BODY`), 한 번 스침(`MENTIONED`)이다.
    스친 공지를 감추면 `상금`이 본문에만 적힌 대회가 빠진다.
    """

    def select(
        self,
        ids: tuple[str, ...],
        found: Mapping[int, Match],
    ) -> FilteredMatches:
        if not found:
            return FilteredMatches({}, {}, frozenset(), False)

        ordered = sorted(found.items(), key=lambda pair: (-pair[1].place, -pair[1].score, pair[0]))
        matches: dict[str, Match] = {}
        places: dict[str, Place] = {}
        title_ids: set[str] = set()
        for i, m in ordered:
            nid = ids[i]
            matches[nid] = m
            places[nid] = m.place
            if m.in_title:
                title_ids.add(nid)

        best = max(m.place for m in found.values())
        return FilteredMatches(
            matches=matches,
            places=places,
            title_ids=frozenset(title_ids),
            in_conditions_only=best is Place.IN_CONDITIONS,
        )
