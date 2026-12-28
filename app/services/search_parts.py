"""검색 대상(공지, 상황, 예정 공지)을 색인 문서로 바꾸고 결과를 엮는 부품."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from app.domain.eligibility import Role
from app.domain.journeys import Journey
from app.domain.mail_address import MASK
from app.domain.notice import Notice
from app.domain.ranking import normalize_title_key
from app.domain.search import FieldIndex, Normalizer, Reading, SearchEngine, SearchKit
from app.domain.series import same_name, series_key, short_name
from app.domain.themes import BY_ID, MORE_BY_ID

if TYPE_CHECKING:
    from app.domain.student import StudentProfile
    from app.services.guide_service import GuideService

_GENERIC_STEP_WORDS = re.compile(r"\b(?:확인|제출|준비|지급|출력|선택|신청서|대상)\b")


def condition_text(notice: Notice) -> str:
    """지원 자격과 갈래 이름. 제외 조건(`휴학생 제외` 등)과 주의사항(`duties`)은 넣지 않는다."""
    elig = notice.eligibility
    parts = [
        *(c.text for c in elig.conditions if c.role is not Role.EXCLUDE),
        *elig.tags,
        *(p.name for p in elig.programs),
        *(p.open_to for p in elig.programs),
    ]
    if not elig.conditions and elig.summary_text:
        parts.append(elig.summary_text)
    return " ".join(p for p in parts if p)


def search_fields(notice: Notice, body: str) -> dict[str, str]:
    """공지 하나를 찾을 칸들."""
    facts = [notice.benefit_text, *(d.label for d in notice.deadlines)]
    return {
        "title": notice.title,
        "source": f"{notice.department} {notice.college}",
        "topics": " ".join(notice.topics),
        "conditions": condition_text(notice),
        "summary": notice.summary,
        "facts": " ".join(facts),
        "body": body.replace(MASK, " "),  # `이메일`을 찾는데 주소를 가린 자리가 나오지 않게 한다
    }


def _journey_fields(j: Journey, normalizer: Normalizer) -> dict[str, str]:
    """상황의 이름과 하위 갈래. 다른 상황으로 보내는 단계와 일반 동작어는 뺀다."""
    cleaned_regex = re.sub(r"\\s[*+?]", "", j.notices)
    notice_words = " ".join(re.findall(r"[가-힣A-Za-z0-9]{2,}", cleaned_regex))
    fig_words = ""
    if j.figure and j.figure.get("kind") == "table":
        rows = [
            str(r[0])
            for r in j.figure.get("rows", ())
            if r and len(str(r[0])) >= 2 and not any(ch.isdigit() for ch in str(r[0]))
        ]
        fig_words = " ".join(rows)
    raw_steps = " ".join(s.title for s in j.steps if not s.guide)
    steps = _GENERIC_STEP_WORDS.sub(" ", raw_steps)
    theme_obj = BY_ID.get(j.theme) or MORE_BY_ID.get(j.theme)
    theme_title = theme_obj.title if theme_obj else ""
    # 주제 대표 상황(rest)은 주제 이름(`졸업`)으로도 잘 맞게 한다
    head = f"{j.tab} {j.label} {j.task}" + (f" {theme_title}" if j.rest else "")
    return {
        "title": normalizer.text(head),
        "conditions": normalizer.text(f"{steps} {notice_words} {fig_words}"),
    }


def is_same_as_open(item_name: str, open_notices: Sequence[Notice]) -> bool:
    """예정 공지가 지금 열려 있는 공지와 같은 것인지 본다."""
    u_series = series_key(item_name)
    u_short = short_name(item_name)
    u_norm = normalize_title_key(item_name)
    for notice in open_notices:
        if u_norm and u_norm == normalize_title_key(notice.title):
            return True
        if len(u_short) >= 2 and u_short == short_name(notice.title):
            return True
        n_series = series_key(notice.title)
        if u_series and n_series and same_name(u_series, n_series):
            return True
    return False


class SituationIndex:
    """가이드 상황 색인. 한 번만 지어 두고 요청마다 다시 짓지 않는다."""

    def __init__(self, journeys: Sequence[Journey], normalizer: Normalizer) -> None:
        self._journeys = tuple(journeys)
        self._by_key = {j.key: j for j in self._journeys}
        self._order = {j.key: idx for idx, j in enumerate(self._journeys)}
        self._index = FieldIndex({j.key: _journey_fields(j, normalizer) for j in self._journeys})

    def search(
        self,
        reading: Reading,
        kit: SearchKit,
        guide: GuideService,
        profile: StudentProfile | None,
        *,
        cards: Sequence[Notice] | None = None,
    ) -> list[dict[str, Any]]:
        if not self._journeys:
            return []
        res = SearchEngine(self._index, kit.reader).search_reading(reading)
        if not res.scores:
            return []
        ranked_keys = sorted(
            res.scores,
            key=lambda k: (
                -res.scores[k],
                0 if self._by_key[k].rest else 1,
                self._order[k],
            ),
        )
        live_by_key = guide.situation_dates(ranked_keys, profile, cards=cards)

        out: list[dict[str, Any]] = []
        for key in ranked_keys:
            j = self._by_key[key]
            theme_obj = BY_ID.get(j.theme) or MORE_BY_ID.get(j.theme)
            live = live_by_key.get(key, {})
            out.append(
                {
                    "theme": j.theme,
                    "theme_title": theme_obj.title if theme_obj else "",
                    "id": j.id,
                    "tab": j.tab,
                    "label": j.label,
                    "mascot": j.mascot,
                    "when": live.get("when"),
                    "big": str(live.get("big") or j.big),
                    "small": str(live.get("small") or j.small),
                }
            )
        return out


class UpcomingIndex:
    """예정 공지 색인. 예정 공지가 바뀔 때만 다시 짓는다."""

    def __init__(self, items: Sequence[dict[str, object]], normalizer: Normalizer) -> None:
        self._items = tuple(items)
        self._by_id = {str(item["id"]): item for item in self._items}
        self._index = FieldIndex(
            {
                str(item["id"]): {
                    "title": normalizer.text(str(item.get("name", ""))),
                    "source": normalizer.text(str(item.get("department", ""))),
                }
                for item in self._items
            }
        )

    def search(
        self,
        reading: Reading,
        kit: SearchKit,
        open_notices: Sequence[Notice],
    ) -> list[dict[str, object]]:
        if not self._items:
            return []
        res = SearchEngine(self._index, kit.reader).search_reading(reading)
        if not res.scores:
            return []
        kept = [
            self._by_id[uid]
            for uid in sorted(
                res.scores,
                key=lambda uid: (-res.scores[uid], str(self._by_id[uid].get("starts_on", ""))),
            )
            if not is_same_as_open(str(self._by_id[uid].get("name", "")), open_notices)
        ]
        return kept


def empty_search_payload() -> dict[str, Any]:
    return {
        "query": "",
        "corrected": "",
        "in_conditions_only": False,
        "has_title_notice": False,
        "situations": [],
        "notices": [],
        "passing_ids": [],
        "upcoming": [],
        "questions": [],
        "past": {"items": [], "total": 0, "page": 1, "pages": 1},
        "counts": {"notice": 0, "upcoming": 0, "ask": 0, "situations": 0, "past": 0},
    }


def open_notices_from(cards: Sequence[Notice], now: datetime) -> list[Notice]:
    return [n for n in cards if not n.is_ad and not n.is_closed(now)]
