"""`내 일정`이 다루는 학기. 학기가 시작하기 넉 달 전부터 그 학기의 일을 챙긴다."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

# 국가장학금 1차가 11월 하순과 5월 하순에 열린다. 그때부터 다음 학기의 일이다
FIRST_FROM, SECOND_FROM = 11, 5
_NAMED = re.compile(r"(20\d{2})\s*(?:학년도|년도|년)\s*([12])\s*학기")


@dataclass(frozen=True, slots=True)
class Term:
    year: int
    half: int  # 1학기나 2학기

    @classmethod
    def at(cls, day: date) -> Term:
        if day.month >= FIRST_FROM:
            return cls(day.year + 1, 1)
        return cls(day.year, 1 if day.month < SECOND_FROM else 2)

    @classmethod
    def named_in(cls, title: str) -> Term | None:
        """제목에 적힌 학기."""
        named = _NAMED.search(title)
        return cls(int(named[1]), int(named[2])) if named else None

    @property
    def id(self) -> str:
        return f"{self.year}-{self.half}"

    @property
    def title(self) -> str:
        return f"{self.year}년 {self.half}학기"

    @property
    def starts_on(self) -> str:
        """이 학기의 일을 챙기기 시작하는 날."""
        return f"{self.year - 1}-{FIRST_FROM}-01" if self.half == 1 else f"{self.year}-05-01"

    @property
    def ends_on(self) -> str:
        return f"{self.year}-04-30" if self.half == 1 else f"{self.year}-10-31"

    def years_ago(self, years: int) -> Term:
        return Term(self.year - years, self.half)

    def has(self, title: str, posted_at: str) -> bool:
        """이 학기의 공지인가. 제목에 적힌 학기를 먼저 본다. 12월에도 2학기 글이 올라온다."""
        if self.named_in(title) not in (None, self):
            return False
        return self.starts_on <= posted_at[:10] <= self.ends_on

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "ends_on": self.ends_on}
