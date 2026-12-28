"""외부 연동 추상 인터페이스 (Ports)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.domain.earlier_reading import EarlierReading
from app.domain.notice import (
    DeadlineSpec,
    EligibilityCriteria,
    NoticePurpose,
)


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """AI 또는 규칙 분석기가 반환하는 표준화 결과."""

    purpose: NoticePurpose
    summary: str
    benefit_text: str
    apply_method: str
    apply_url: str
    eligibility: EligibilityCriteria
    deadlines: tuple[DeadlineSpec, ...]
    confidence: float
    source: str  # anthropic | rule
    topics: tuple[str, ...] = ()  # 비슷한 공지를 찾을 때 쓰는 주제어
    poster_index: int = -1  # 표지로 쓸 만한 포스터의 순서(images 기준 0부터). 없으면 -1
    checked: bool = False  # 미리 읽고 검수한 답이다. 비어 있는 칸도 정말 없는 것이다
    saw_every_image: bool = True  # 준 그림을 끝까지 보았는가. 못 본 그림에 마감이 있을 수 있다
    is_spam: bool = False  # 게시판에 올라온 광고. 저장은 하되 학생에게 보이지 않는다
    read_by: str = ""  # 미리 읽은 답이면 seed, 배포 없이 넣은 고침이면 fix
    answer_id: str = ""  # 쓴 고침의 지문


class NoticeAIAnalyzer(ABC):
    @abstractmethod
    def analyze(
        self,
        *,
        title: str,
        body_text: str,
        board_label: str,
        department: str,
        posted_at: str,
        attachment_texts: list[tuple[str, str]] | None = None,
        images: list[tuple[str, bytes]] | None = None,
        earlier: EarlierReading | None = None,
        mark: str = "",
    ) -> AnalysisResult:
        raise NotImplementedError


class OAuthProviderGateway(ABC):
    @abstractmethod
    def build_authorize_url(self, state: str, redirect_uri: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def exchange_code_and_fetch_profile(self, code: str, redirect_uri: str) -> tuple[str, str]:
        """(provider_user_id, nickname) 반환. `redirect_uri`는 인가를 시작할 때와 같아야 한다."""
        raise NotImplementedError
