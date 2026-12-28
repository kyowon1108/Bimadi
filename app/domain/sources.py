"""공지를 올린 곳. 학과, 단과대학, 학교 본부 가운데 어디인지 가리고 센다."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum
from typing import Protocol

from app.domain.departments import (
    COLLEGE_OF_DEPARTMENT,
    COLLEGES_AND_DEPARTMENTS,
    FOR_ALL_UNDERGRADUATES,
)
from app.domain.notice import Notice
from app.domain.student import StudentProfile

_HEAD_TAG = re.compile(r"\[([^\]]{2,30})\]")
# 학교 본부 게시판. 단과대학이 올린 글도 여기 있으면 모두에게 알리는 글이다
WHOLE_SCHOOL = "kw-notice"


def is_for_one_group(notice: Notice) -> bool:
    """한 학과나 단과대학, 대학원이 제 게시판에 올린 글인가."""
    where = notice.department
    if where in FOR_ALL_UNDERGRADUATES:
        tags = {t for tag in _HEAD_TAG.findall(notice.title) for t in re.split(r"[\s/,·&]+", tag)}
        return notice.source_board != WHOLE_SCHOOL and bool(tags & COLLEGE_OF_DEPARTMENT.keys())
    ours = where in COLLEGE_OF_DEPARTMENT or where in COLLEGES_AND_DEPARTMENTS
    return notice.source_board != WHOLE_SCHOOL and (ours or where.endswith("대학원"))


# 대학원 게시판이 옮겨 온 바깥의 모집과, 학부생이 지원하는 과정
_FOR_UNDERGRADUATES = re.compile(r"외부\s*기관|학\s*·?\s*석사\s*연계\s*과정")


def is_open_to_undergraduates(notice: Notice) -> bool:
    """대학원 게시판의 글이지만 학부생도 보아야 하는가."""
    return notice.department.endswith("대학원") and bool(_FOR_UNDERGRADUATES.search(notice.title))


class NoticeScope(StrEnum):
    ALL = "all"
    DEPT = "dept"
    COLLEGE = "college"
    HQ = "hq"


class Posted(Protocol):
    """어디서 올렸는지 물을 수 있는 글. 지금 공지와 지난 공지가 함께 쓴다."""

    @property
    def title(self) -> str: ...
    @property
    def department(self) -> str: ...
    @property
    def college(self) -> str: ...


def names_for(profile: StudentProfile | None, scope: NoticeScope, chosen: str) -> tuple[str, ...]:
    """고른 이름이 없으면 내 학과와 복수전공, 그 단과대학이다."""
    if chosen:
        return (chosen,)
    if profile is None:
        return ()
    return profile.departments if scope is NoticeScope.DEPT else profile.colleges


class SourceDirectory:
    """단과대학과 학과 이름표로 공지 하나가 어디 글인지 안다."""

    def __init__(self, catalog: Mapping[str, Sequence[str]]) -> None:
        self._catalog = {college: tuple(names) for college, names in catalog.items()}
        self._college_of = {d: c for c, names in self._catalog.items() for d in names}

    def college_of(self, notice: Posted) -> str:
        """본부에서 올렸으면 빈 글자. 메인 게시판에 단과대학이 올린 글도 단과대학 글이다."""
        if notice.department in self._catalog:
            return notice.department
        return self._college_of.get(notice.department, "") or (
            notice.college if notice.college in self._catalog else ""
        )

    def is_from_department(self, notice: Posted, department: str) -> bool:
        """학과가 올렸거나, 단과대학 게시판에 `[경영학부]`처럼 그 학과 이름을 달고 올라왔다."""
        if department in self._catalog and department not in self._college_of:
            return self.college_of(notice) == department  # 단과대학 이름을 골랐다
        if notice.department == department:
            return True
        if notice.department != self._college_of.get(department):
            return False
        tags = {t for tag in _HEAD_TAG.findall(notice.title) for t in re.split(r"[\s/,·&]+", tag)}
        return department in tags

    def within(self, notice: Posted, scope: NoticeScope, names: Sequence[str]) -> bool:
        if scope is NoticeScope.DEPT:
            return any(self.is_from_department(notice, name) for name in names)
        if scope is NoticeScope.COLLEGE:
            return self.college_of(notice) in names
        if scope is NoticeScope.HQ:
            return not self.college_of(notice)
        return True

    def overview(
        self,
        notices: Sequence[Notice],
        departments: Sequence[str],
        colleges: Sequence[str],
        count: Callable[[list[Notice]], int],
    ) -> dict[str, object]:
        """올린 곳마다 몇 건인지. `count`는 같은 공지를 합쳐 센다."""

        def total(scope: NoticeScope, names: Sequence[str] = ()) -> int:
            return count([n for n in notices if self.within(n, scope, names)])

        return {
            "hq": total(NoticeScope.HQ),
            "mine": {
                "departments": list(departments),
                "total": total(NoticeScope.DEPT, departments),
            }
            if departments
            else None,
            "my_college": {
                "colleges": list(colleges),
                "total": total(NoticeScope.COLLEGE, colleges),
            }
            if colleges
            else None,
            "colleges": [
                {
                    "college": college,
                    "total": total(NoticeScope.COLLEGE, (college,)),
                    "departments": [
                        {"name": name, "total": total(NoticeScope.DEPT, (name,))} for name in names
                    ],
                }
                for college, names in self._catalog.items()
            ],
        }
