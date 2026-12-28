"""참값을 아는 마감을 마구 섞어 만든다. 이름, 나뉨, 합쳐짐, 때, 차례가 저마다 달라진다."""

from __future__ import annotations

import random
from dataclasses import dataclass

from app.domain.deadline_audience import grades_in
from app.domain.departments import COLLEGES_AND_DEPARTMENTS
from app.domain.notice import DeadlineSpec
from tests.support.notices import due

COLLEGES = [c for c in COLLEGES_AND_DEPARTMENTS if c != "인제니움학부대학"]
SHORT = dict(zip(COLLEGES, "인융 전정 공과 자연 인문사회 정책법 경영 참빛".split(), strict=True))
ENDS = [f"2027-02-{day}T{hour}:00" for day in (18, 19, 22) for hour in (12, 15)]


@dataclass(frozen=True)
class MixedDay:
    """참값을 아는 하루. 누구의 날인지는 만든 쪽이 안다."""

    spec: DeadlineSpec
    colleges: frozenset[str]
    grades: frozenset[int]


def _name(rng: random.Random, colleges: list[str], grade: str) -> str:
    what = rng.choice(["수강신청", "신청"])
    if len(colleges) == len(COLLEGES):
        return f"{grade} {what}"
    full = rng.choice(["·", ", "]).join(colleges)
    short = rng.choice(["·", ", "]).join(SHORT[c] for c in colleges)
    return rng.choice(
        [
            f"{grade} {what}",  # 누구의 날인지 근거에만 있다
            f"{grade}({full}) {what}",
            f"{grade}({short}) {what}",
            f"{full} {grade} {what}",
            f"{short} {grade} {what}",
            f"{short} {grade}(건축학과 5학년) {what}",
        ]
    )


def mixed_reading(rng: random.Random) -> list[MixedDay]:
    """단과대학을 한두 묶음이나 세 묶음으로 나누고, 이름과 때와 차례를 마음대로 정한다."""
    days: list[MixedDay] = []
    for grade in ("2~4학년", "1학년"):
        names = rng.sample(COLLEGES, len(COLLEGES))
        cuts = sorted(rng.sample(range(1, len(names)), rng.randint(0, 2)))
        ends = rng.sample(ENDS, len(cuts) + 1)
        for low, high, end in zip([0, *cuts], [*cuts, len(names)], ends, strict=True):
            some = names[low:high]
            quote = ", ".join(some) if cuts else "전체"
            spec = due(_name(rng, some, grade), end, quote=quote)
            days.append(MixedDay(spec, frozenset(some), frozenset(grades_in(grade))))
    days.append(
        MixedDay(due("수강 정정", "2027-03-08T17:00"), frozenset(COLLEGES), frozenset(range(1, 5)))
    )
    rng.shuffle(days)
    return days
