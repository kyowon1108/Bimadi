"""저장소 추상 인터페이스 (Ports)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Collection, Iterator, Sequence
from typing import Any

from app.domain.campus import AcademicEvent, DailyCafeteriaMenu
from app.domain.deadline_change import MovedDeadline
from app.domain.notice import Notice
from app.domain.student import BookmarkItem, StudentProfile


class NoticeRepository(ABC):
    @abstractmethod
    def number_deadlines(self, at_once: int = 20) -> int:
        raise NotImplementedError

    @abstractmethod
    def numbers_handed_down(self, since: str) -> dict[str, int]:
        raise NotImplementedError

    @abstractmethod
    def upsert_many(self, notices: list[Notice], *, may_erase: bool = False) -> int:
        raise NotImplementedError

    @abstractmethod
    def list_all(self, *, include_sample: bool = True) -> list[Notice]:
        raise NotImplementedError

    @abstractmethod
    def list_cards(self) -> list[Notice]:
        """화면 목록용. 본문은 앞부분만 있다."""
        raise NotImplementedError

    @abstractmethod
    def list_body_texts(self) -> dict[str, str]:
        """검색용. 공지 번호와 본문 앞부분."""
        raise NotImplementedError

    @abstractmethod
    def revision(self) -> int:
        """공지가 하나라도 바뀌면 달라지는 번호."""
        raise NotImplementedError

    @abstractmethod
    def get_many(self, notice_ids: Collection[str]) -> dict[str, Notice]:
        raise NotImplementedError

    @abstractmethod
    def get_by_id(self, notice_id: str) -> Notice | None:
        raise NotImplementedError

    @abstractmethod
    def save_body(self, notice_id: str, page: dict[str, Any]) -> None:
        """화면에 보일 문단과 표를 남긴다."""
        raise NotImplementedError

    @abstractmethod
    def body(self, notice_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def list_without_body(self) -> list[Notice]:
        raise NotImplementedError

    @abstractmethod
    def count_real(self) -> int:
        raise NotImplementedError

    @abstractmethod
    def get_cached_analysis(self, content_hash: str) -> dict[str, object] | None:
        raise NotImplementedError

    @abstractmethod
    def save_cached_analysis(
        self, content_hash: str, source: str, payload: dict[str, object]
    ) -> None:
        raise NotImplementedError


class StudentRepository(ABC):
    @abstractmethod
    def get_by_id(self, student_id: str) -> StudentProfile | None:
        raise NotImplementedError

    @abstractmethod
    def get_by_kakao_id(self, kakao_id: str) -> StudentProfile | None:
        raise NotImplementedError

    @abstractmethod
    def save(self, profile: StudentProfile) -> StudentProfile:
        raise NotImplementedError

    @abstractmethod
    def touch(self, student_id: str) -> None:
        """마지막으로 쓴 때만 고친다. 다른 값은 그사이 바뀌었을 수 있다."""
        raise NotImplementedError

    @abstractmethod
    def delete(self, student_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete_inactive(self, *, guest_before: str, member_before: str) -> int:
        raise NotImplementedError


class BookmarkRepository(ABC):
    @abstractmethod
    def list_for_student(self, student_id: str) -> list[BookmarkItem]:
        raise NotImplementedError

    @abstractmethod
    def save(self, item: BookmarkItem) -> BookmarkItem:
        raise NotImplementedError

    @abstractmethod
    def delete(self, student_id: str, notice_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def set_applied(self, student_id: str, notice_id: str, applied_at: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def students_who_registered(self, notice_ids: Collection[str]) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def registered_by_student(self) -> Iterator[list[BookmarkItem]]:
        raise NotImplementedError

    @abstractmethod
    def without_ids(self) -> list[BookmarkItem]:
        raise NotImplementedError

    @abstractmethod
    def keep_ids(self, changed: Sequence[tuple[BookmarkItem, BookmarkItem]]) -> int:
        raise NotImplementedError

    @abstractmethod
    def notices_registered_on(self, days: Collection[str]) -> set[str]:
        raise NotImplementedError

    @abstractmethod
    def move_deadlines(
        self,
        student_id: str,
        saved_as: Collection[str],
        moved: Sequence[MovedDeadline],
        notice_id: str,
        day: str,
    ) -> None:
        raise NotImplementedError


class CampusInfoRepository(ABC):
    @abstractmethod
    def replace_meals(self, week_key: str, days: list[DailyCafeteriaMenu], note: str = "") -> None:
        raise NotImplementedError

    @abstractmethod
    def list_meal_weeks(self) -> dict[str, tuple[list[DailyCafeteriaMenu], str]]:
        raise NotImplementedError

    @abstractmethod
    def list_meals(self) -> tuple[list[DailyCafeteriaMenu], str, str]:
        raise NotImplementedError

    @abstractmethod
    def replace_calendar(self, year: int, events: list[AcademicEvent]) -> None:
        raise NotImplementedError

    @abstractmethod
    def list_calendar(
        self, start: str | None = None, end: str | None = None, query: str = ""
    ) -> list[AcademicEvent]:
        raise NotImplementedError

    @abstractmethod
    def record_sync(self, source: str, status: str, summary: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def last_sync(self) -> dict[str, str]:
        raise NotImplementedError
