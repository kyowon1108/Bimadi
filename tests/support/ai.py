"""답을 정해 둔 AI. 밖에 묻지 않는다."""

from __future__ import annotations

from dataclasses import replace

from app.adapters.ai.rule_analyzer import RuleBasedNoticeAnalyzer
from app.domain.eligibility import READING_EDITION


class FakeAI(RuleBasedNoticeAnalyzer):
    """규칙이 찾은 것을 AI가 답한 것처럼 돌려준다."""

    ai_enabled = True
    has_budget = True
    finds_nothing = False
    quoted = True

    def __init__(self, *, backfilling: bool = False) -> None:
        super().__init__()
        self.backfilling = backfilling
        self.read: list[str] = []
        self.images: list[int] = []  # 부를 때마다 함께 본 그림의 수

    def analyze(self, **kw):
        found = super().analyze(**kw)
        if not self.has_budget:
            return found
        if self.finds_nothing:
            found = replace(found, deadlines=())
        self.read.append(kw["body_text"])
        self.images.append(len(kw["images"]))
        edition = READING_EDITION if self.quoted else 0
        who = replace(found.eligibility, quoted=self.quoted, edition=edition)
        return replace(found, source="anthropic", eligibility=who)
