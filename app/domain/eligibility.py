"""누가 신청할 수 있는가. 조건은 원문에서 읽은 것만 담고, 되는지는 이 파일 한 곳에서만 정한다."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from app.domain.deadline_audience import grades_in
from app.domain.departments import COLLEGES_AND_DEPARTMENTS

if TYPE_CHECKING:
    from app.domain.student import StudentProfile


class Fit(StrEnum):
    """나도 되는가. 분명하지 않으면 늘 CHECK다."""

    YES = "yes"
    NO = "no"
    CHECK = "check"


class Role(StrEnum):
    MUST = "must"  # 갖춰야 한다
    EXCLUDE = "exclude"  # 해당하면 안 된다
    EXCEPTION = "exception"  # 앞의 조건이 다르게 적용되는 사람


class About(StrEnum):
    """내 정보와 견줄 수 있는 것. 나머지는 모두 OTHER다."""

    GRADE = "grade"
    STATUS = "status"
    MAJOR = "major"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Condition:
    """원문에 적힌 조건 하나."""

    text: str
    role: Role = Role.MUST
    program: str = ""  # 한 공지에 프로그램이 여럿일 때 그 이름. 모두에게 해당하면 빈 글자
    about: About = About.OTHER
    values: tuple[str, ...] = ()
    is_now: bool = True  # 지금의 학년과 재학 상태로 따지는가. 다음 학기 기준이면 False
    quote: str = ""
    from_image: bool = False
    is_sure: bool = False  # 원문의 그 마디가 분명한 조건뿐이다. 아니면 안 된다고 하지 않는다

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "role": self.role.value,
            "program": self.program,
            "about": self.about.value,
            "values": list(self.values),
            "is_now": self.is_now,
            "quote": self.quote,
            "from_image": self.from_image,
            "is_sure": self.is_sure,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> Condition:
        return cls(
            text=str(raw.get("text", "")),
            role=Role(raw.get("role", "must")),
            program=str(raw.get("program", "")),
            about=About(raw.get("about", "other")),
            values=tuple(str(v) for v in raw.get("values", [])),
            is_now=bool(raw.get("is_now", True)),
            quote=str(raw.get("quote", "")),
            from_image=bool(raw.get("from_image", False)),
            is_sure=bool(raw.get("is_sure", False)),
        )


@dataclass(frozen=True, slots=True)
class Duty:
    """안 하면 떨어지거나 취소되는 일."""

    text: str
    quote: str = ""
    from_image: bool = False

    def to_dict(self) -> dict[str, object]:
        return {"text": self.text, "quote": self.quote, "from_image": self.from_image}

    @classmethod
    def from_dict(cls, raw: dict) -> Duty:
        return cls(
            str(raw.get("text", "")), str(raw.get("quote", "")), bool(raw.get("from_image", False))
        )


class Slot(StrEnum):
    """신청하는 데 필요한 사실의 갈래. 적힌 차례대로 보인다."""

    PAPER = "paper"  # 내는 서류
    WHERE = "where"  # 내는 곳과 묻는 곳
    SELECT = "select"  # 뽑는 방법
    ACTIVITY = "activity"  # 뽑힌 뒤 하는 일의 기간, 시간, 장소


@dataclass(frozen=True, slots=True)
class Detail:
    """조건도 주의도 아니지만 신청하려면 알아야 하는 사실 하나."""

    text: str
    slot: Slot
    program: str = ""  # 한 프로그램에만 해당하면 그 이름
    quote: str = ""
    from_image: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "slot": self.slot.value,
            "program": self.program,
            "quote": self.quote,
            "from_image": self.from_image,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> Detail:
        return cls(
            text=str(raw.get("text", "")),
            slot=Slot(raw["slot"]),
            program=str(raw.get("program", "")),
            quote=str(raw.get("quote", "")),
            from_image=bool(raw.get("from_image", False)),
        )


class Glance(StrEnum):
    """공지끼리 한눈에 견주는 값. 적힌 차례대로 보인다."""

    PERIOD = "period"  # 뽑힌 뒤 활동하고 배우고 일하는 기간. 신청 기간이 아니다
    PEOPLE = "people"
    PLACE = "place"
    APPLY = "apply"  # 신청하는 길

    @property
    def label(self) -> str:
        return {"period": "활동 기간", "people": "인원", "place": "장소", "apply": "신청"}[
            self.value
        ]


_PERIOD_NAMES = (
    # `인턴십 기간: 2월 초 입사 예정, 6개월`은 기숙사가 아니다. 일하는 말을 먼저 본다
    ("근무 기간", re.compile(r"근무|인턴|실습|근로")),
    ("거주 기간", re.compile(r"입사|입주|거주|생활관|기숙사")),
    ("교육 기간", re.compile(r"교육|연수|강의|수업|과정|캠프")),
    ("사용 기간", re.compile(r"사용|대관|이용|임대")),
)


@dataclass(frozen=True, slots=True)
class GlanceValue:
    """`2027년 2~11월`, `30명`처럼 낱말 하나로 끝나는 값."""

    kind: Glance
    text: str
    quote: str = ""
    from_image: bool = False

    @property
    def label(self) -> str:
        """기간은 원문의 말로 무엇의 기간인지 부른다. 기숙사에 사는 기간은 `활동 기간`이 아니다."""
        if self.kind is not Glance.PERIOD:
            return self.kind.label
        named = (name for name, said in _PERIOD_NAMES if said.search(self.quote))
        return next(named, self.kind.label)

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind.value,
            "text": self.text,
            "quote": self.quote,
            "from_image": self.from_image,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> GlanceValue:
        return cls(
            Glance(raw["kind"]),
            str(raw.get("text", "")),
            str(raw.get("quote", "")),
            bool(raw.get("from_image", False)),
        )


@dataclass(frozen=True, slots=True)
class Program:
    """한 공지가 함께 뽑는 프로그램 하나."""

    name: str
    benefit_text: str = ""
    open_to: str = ""  # 따로 정한 자격이 없을 때 원문이 적은 대상. `관심있는 학생`

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "benefit_text": self.benefit_text, "open_to": self.open_to}

    @classmethod
    def from_dict(cls, raw: dict) -> Program:
        return cls(*(str(raw.get(key, "")) for key in ("name", "benefit_text", "open_to")))


# AI에게 주는 지시문이 크게 바뀌면 올린다. 옛 판으로 읽은 열린 공지를 한 번 다시 읽는다
READING_EDITION = 3
EDITION_WITHOUT_DETAILS = 2  # 서류, 접수처, 선발, 활동을 따로 뽑기 전


@dataclass(frozen=True, slots=True)
class EligibilityCriteria:
    """지원 자격과 꼭 지킬 일.

    `quoted`가 아닌 것은 예전 분석이다. 그때는 인용이 없어 `안 됨`이라고 단정하지 않는다.
    """

    grades: tuple[int, ...] = ()
    colleges: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()
    undergrad_only: bool = False
    grad_only: bool = False
    summary_text: str = ""
    tags: tuple[str, ...] = ()  # 짧은 조건. 예전 분석과 찾기가 쓴다
    conditions: tuple[Condition, ...] = ()
    programs: tuple[Program, ...] = ()
    duties: tuple[Duty, ...] = ()
    details: tuple[Detail, ...] = ()
    glance: tuple[GlanceValue, ...] = ()
    ended_quote: str = ""  # 원문이 이미 끝났다고 밝힌 말
    edition: int = 0  # 몇 판 지시문으로 읽었는가. 적혀 있지 않으면 0
    quoted: bool = False  # 조건마다 원문을 옮겨 적게 하고 읽었는가
    dropped: tuple[str, ...] = ()  # 원문과 맞지 않아 버린 조건의 말. 관리자만 본다
    forgotten: tuple[str, ...] = ()  # 전에는 읽었는데 새 답에 없는 말. 관리자만 본다
    unanswered: tuple[str, ...] = ()  # 다시 물어도 답이 오지 않은 원문의 줄. 관리자만 본다
    lost_exception: bool = False  # 원문과 맞지 않아 버린 예외가 있다. 그러면 안 된다고 하지 않는다

    @property
    def is_old_analysis(self) -> bool:
        return not (self.quoted or self.conditions or self.programs)

    @property
    def with_exceptions(self) -> set[str]:
        """예외가 적힌 프로그램. 모두에게 해당하는 예외는 빈 글자다."""
        return {c.program for c in self.conditions if c.role is Role.EXCEPTION}

    @property
    def is_empty(self) -> bool:
        return not (
            self.summary_text
            or self.tags
            or self.grades
            or self.departments
            or self.colleges
            or self.grad_only
            or self.conditions
            or self.duties
            or self.details
            or self.ended_quote
        )

    def details_by_slot(self) -> list[dict[str, object]]:
        """화면이 받는 모양. 값이 있는 갈래만 정한 차례대로 준다."""
        found = [(slot, [d for d in self.details if d.slot is slot]) for slot in Slot]
        return [
            {"slot": slot.value, "items": [{"text": d.text, "program": d.program} for d in items]}
            for slot, items in found
            if items
        ]

    def glance_rows(self) -> list[dict[str, str]]:
        """화면이 받는 모양. 하나뿐이면 견줄 것이 없어 비운다."""
        found = {g.kind: g.text for g in self.glance}
        if len(found) < 2:
            return []
        label = {g.kind: g.label for g in self.glance}
        return [{"label": label[kind], "value": found[kind]} for kind in Glance if kind in found]

    def map_text(self, change: Callable[[str], str]) -> EligibilityCriteria:
        """사람이 읽는 글을 모두 바꾼다. 저장하기 전에 개인정보를 가릴 때 쓴다."""
        return replace(
            self,
            summary_text=change(self.summary_text),
            tags=tuple(change(t) for t in self.tags),
            conditions=tuple(
                replace(c, text=change(c.text), program=change(c.program), quote=change(c.quote))
                for c in self.conditions
            ),
            programs=tuple(
                Program(change(p.name), change(p.benefit_text), change(p.open_to))
                for p in self.programs
            ),
            duties=tuple(
                replace(d, text=change(d.text), quote=change(d.quote)) for d in self.duties
            ),
            details=tuple(
                replace(d, text=change(d.text), program=change(d.program), quote=change(d.quote))
                for d in self.details
            ),
            glance=tuple(
                replace(g, text=change(g.text), quote=change(g.quote)) for g in self.glance
            ),
            ended_quote=change(self.ended_quote),
            dropped=tuple(change(text) for text in self.dropped),
            forgotten=tuple(change(text) for text in self.forgotten),
            unanswered=tuple(change(text) for text in self.unanswered),
        )

    def filled_from(self, older: EligibilityCriteria) -> EligibilityCriteria:
        """새로 읽은 답에 빠진 조건과 할 일을 원문에 남은 옛것으로 채운다.

        끝났다는 말은 새 답만 따른다.
        """
        if self.is_empty and not (older.conditions or older.duties or older.details):
            return (
                self
                if older.is_empty
                else replace(older, ended_quote="", edition=max(self.edition, older.edition))
            )
        filled = self
        if older.conditions and not self.conditions:
            filled = replace(
                older,
                summary_text=self.summary_text or older.summary_text,
                ended_quote=self.ended_quote,
                edition=self.edition,
                duties=self.duties,
                details=self.details,
                glance=self.glance,
            )
        # 예외를 버렸거나 새 답이 빠뜨렸으면 안 된다고 하지 않는다
        forgot = older.with_exceptions - self.with_exceptions
        if self.lost_exception or older.lost_exception or forgot:
            filled = replace(filled, lost_exception=True)
        if filled.duties or filled.details:
            return (
                filled  # 예전에 주의로 읽은 서류를 새 답은 details에 담는다. 두 번 보이지 않게 한다
            )
        return replace(filled, duties=older.duties, details=older.details)

    def to_dict(self) -> dict[str, object]:
        """저장하는 모양. 새 칸은 값이 있을 때만 적어 예전 자료와 같은 모양을 지킨다."""
        data: dict[str, object] = {
            "grades": list(self.grades),
            "colleges": list(self.colleges),
            "departments": list(self.departments),
            "undergrad_only": self.undergrad_only,
            "grad_only": self.grad_only,
            "summary_text": self.summary_text,
            "tags": list(self.tags),
        }
        if self.conditions:
            data["conditions"] = [c.to_dict() for c in self.conditions]
        if self.programs:
            data["programs"] = [p.to_dict() for p in self.programs]
        if self.duties:
            data["duties"] = [d.to_dict() for d in self.duties]
        if self.details:
            data["details"] = [d.to_dict() for d in self.details]
        if self.glance:
            data["glance"] = [g.to_dict() for g in self.glance]
        if self.ended_quote:
            data["ended_quote"] = self.ended_quote
        if self.quoted:
            data["quoted"] = True
        if self.edition:
            data["edition"] = self.edition
        if self.lost_exception:
            data["lost_exception"] = True
        if self.dropped:
            data["dropped"] = list(self.dropped)
        if self.forgotten:
            data["forgotten"] = list(self.forgotten)
        if self.unanswered:
            data["unanswered"] = list(self.unanswered)
        return data

    @classmethod
    def from_dict(cls, raw: dict) -> EligibilityCriteria:
        return cls(
            grades=tuple(int(g) for g in raw.get("grades", [])),
            colleges=tuple(str(c) for c in raw.get("colleges", [])),
            departments=tuple(str(d) for d in raw.get("departments", [])),
            undergrad_only=bool(raw.get("undergrad_only", False)),
            grad_only=bool(raw.get("grad_only", False)),
            summary_text=str(raw.get("summary_text", "")),
            tags=tuple(str(t) for t in raw.get("tags", [])),
            conditions=tuple(Condition.from_dict(c) for c in raw.get("conditions", [])),
            programs=tuple(Program.from_dict(p) for p in raw.get("programs", [])),
            duties=tuple(Duty.from_dict(d) for d in raw.get("duties", [])),
            details=tuple(Detail.from_dict(d) for d in raw.get("details", [])),
            glance=tuple(GlanceValue.from_dict(g) for g in raw.get("glance", [])),
            ended_quote=str(raw.get("ended_quote", "")),
            quoted=bool(raw.get("quoted", bool(raw.get("conditions")))),
            edition=int(raw.get("edition", 0)),
            lost_exception=bool(raw.get("lost_exception", False)),
            dropped=tuple(str(text) for text in raw.get("dropped", [])),
            forgotten=tuple(str(text) for text in raw.get("forgotten", [])),
            unanswered=tuple(str(text) for text in raw.get("unanswered", [])),
        )


ENROLLED, ON_LEAVE, GRADUATE = "재학", "휴학", "대학원"
_MY_STATUS = {"enrolled": ENROLLED, "leave": ON_LEAVE}
# 3월에 학년이 오른다. 겨울에 받는 신청은 지금 학년인지 새 학년인지 글마다 다르다
_BETWEEN_YEARS = (12, 1, 2)
_COLLEGES = frozenset(COLLEGES_AND_DEPARTMENTS)
_SCHOOL_YEAR = re.compile(r"(20\d\d)\s*학년도")
# 괄호 안에 학년과 `대상`뿐인 것만 받는다. `중학교 1~3학년 대상`, `4학년 대상 우선`은 다른 말이다
_ONE_GRADE = r"[1-6]\s*(?:학년)?"
_TITLE_AUDIENCE = re.compile(
    rf"[(\[]\s*(?:학부\s*)?({_ONE_GRADE}(?:\s*[~∼～–,/·ㆍ‧・-]\s*{_ONE_GRADE})*)"
    r"(?<=학년)\s*대상\s*(?:운영\s*)?[)\]]"
)
_GRADE_WORD = re.compile(r"학년(?!도)")
# 가르칠 아이들의 학년일 수 있다. `[1~2학년 대상] 지역아동센터 학습지도 봉사자 모집`.
# `멘토링 신청`, `사회봉사 교과목`, `강사 초청 특강`은 대학생이 받는 것이라 그 학년이 맞다
_OTHER_SCHOOL = re.compile(
    r"초등|중학|고등|중고|초중|청소년|어린이|아동|유아|돌봄|늘봄|방과\s*후|학습\s*지도|과외|대학생"
    r"|교육\s*(?:봉사|기부)|봉사(?:자|단)|자원\s*봉사|봉사\s*(?:모집|신청|활동)"
    r"|(?:멘토|튜터|교사|강사)\s*단?\s*(?:추가\s*)?(?:모집|선발|지원|채용|구인)"
)


class EligibilityJudge:
    """한 학생이 되는지 정한다.

    `안 됨`은 원문에서 뽑은 조건과 내 정보가 분명히 어긋나고 예외가 없을 때만이다.
    """

    def __init__(self, profile: StudentProfile | None, today: date) -> None:
        self._profile = profile
        self._today = today

    def overall(self, who: EligibilityCriteria) -> Fit:
        """공지 전체. 프로그램이 여럿이면 하나라도 되면 된다."""
        if who.is_old_analysis:
            return self._by_old_analysis(who)
        fits = [self.program(who, name) for name in self.program_names(who)]
        if all(f is Fit.NO for f in fits):
            return Fit.NO
        return Fit.YES if Fit.YES in fits else Fit.CHECK

    @staticmethod
    def program_names(who: EligibilityCriteria) -> tuple[str, ...]:
        return tuple(p.name for p in who.programs) or ("",)

    @staticmethod
    def conditions_of(who: EligibilityCriteria, program: str) -> list[Condition]:
        """그 프로그램의 조건과 모두에게 해당하는 조건."""
        return [c for c in who.conditions if c.program in ("", program)]

    def program(self, who: EligibilityCriteria, program: str) -> Fit:
        known = self.conditions_of(who, program)
        excused = self._is_excused(who, program)
        fits = [self.condition(c, excused=excused) for c in known if c.role is not Role.EXCEPTION]
        if Fit.NO in fits:
            return Fit.NO
        return Fit.YES if fits and all(f is Fit.YES for f in fits) else Fit.CHECK

    def _is_excused(self, who: EligibilityCriteria, program: str) -> bool:
        """이 프로그램에 예외가 적혀 있는가. 예외가 있었는데 버렸어도 그렇다."""
        known = self.conditions_of(who, program)
        return who.lost_exception or any(c.role is Role.EXCEPTION for c in known)

    def condition(self, condition: Condition, *, excused: bool = False) -> Fit:
        """`excused`는 이 조건에 예외가 적혀 있다는 뜻이다. 그러면 안 된다고 하지 않는다."""
        fit = self._compare(condition)
        may_refuse = condition.is_sure and not excused
        return fit if may_refuse or fit is not Fit.NO else Fit.CHECK

    def _compare(self, condition: Condition) -> Fit:
        if not condition.values:
            return Fit.CHECK
        if condition.about is About.GRADE:
            inside = self._grade_inside(
                condition.values,
                is_now=condition.is_now,
                this_year=self._is_this_year(condition.quote),
            )
        elif condition.about is About.STATUS:
            inside = self._status_inside(condition)
        elif condition.about is About.MAJOR:
            inside = self._major_inside(condition.values)
        else:
            return Fit.CHECK
        if inside is None:
            return Fit.CHECK
        return Fit.YES if inside == (condition.role is Role.MUST) else Fit.NO

    def is_shut_out_by_title(self, title: str, who: EligibilityCriteria) -> bool:
        """제목이 `(2학년/3학년/4학년 대상)`이라고 못 박았고 내 학년이 분명히 아닌가."""
        said = _TITLE_AUDIENCE.search(title)
        if said is None or who.with_exceptions or who.lost_exception:
            return False
        rest = title[: said.start()] + title[said.end() :]
        if _GRADE_WORD.search(rest) or _OTHER_SCHOOL.search(rest):
            return False
        allowed = {str(grade) for grade in grades_in(said[1])}
        is_now, this_year = not talks_about_later(title), self._is_this_year(title)
        return self._grade_inside(allowed, is_now=is_now, this_year=this_year) is False

    def _is_this_year(self, text: str) -> bool:
        """이번 학년도만 적혀 있는가. 학년도는 3월에 바뀌어 2027년 2월은 2026학년도다."""
        now = self._today.year - (self._today.month < 3)
        return {int(year) for year in _SCHOOL_YEAR.findall(text)} == {now}

    def _grade_inside(
        self, allowed: Iterable[str], *, is_now: bool, this_year: bool = False
    ) -> bool | None:
        """더 위 학년도 내 학년일 수 있는 때가 있다.

        겨울이거나, 다음 학기 기준이거나, 3월이 지났는데 학년을 다시 고르지 않았을 때다.
        겨울이라도 `2026학년도 2~4학년`처럼 이번 학년도를 적었으면(`this_year`) 지금 학년이다.
        """
        grade = self._profile.grade if self._profile else 0
        if grade not in (1, 2, 3, 4):
            return None
        mine, above = str(grade), str(grade + 1)
        climbed = self._marches_since_chosen()
        if climbed and self._today.month >= 9:
            climbed += 1  # 엇학기로 다니면 9월에 한 번 더 오른다
        if not is_now or (self._today.month in _BETWEEN_YEARS and not this_year):
            climbed += 1
        if climbed:
            return self._share((str(grade + n) for n in range(climbed + 1)), allowed)
        if mine in set(allowed):
            return True
        # 엇학기로 다니면 9월에 학년이 오른다
        september = f"{self._today.year}-09-01"
        moved_up = self._chosen_on < september <= self._today.isoformat()
        return None if moved_up and above in set(allowed) else False

    @property
    def _chosen_on(self) -> str:
        saved = self._profile.grade_saved_on[:10] if self._profile else ""
        return saved or self._today.isoformat()

    def _marches_since_chosen(self) -> int:
        """학년을 고른 뒤 새 학년도가 몇 번 시작했는가."""
        years = range(int(self._chosen_on[:4]), self._today.year + 1)
        return sum(self._chosen_on < f"{y}-03-01" <= self._today.isoformat() for y in years)

    @staticmethod
    def _share(mine: Iterable[str], allowed: Iterable[str]) -> bool | None:
        """모두 들면 True, 하나도 안 들면 False, 일부만이거나 내 값을 모르면 None."""
        hits = [value in set(allowed) for value in mine]
        if not hits or (any(hits) and not all(hits)):
            return None
        return hits[0]

    def _status_inside(self, condition: Condition) -> bool | None:
        mine = _MY_STATUS.get(self._profile.enrollment if self._profile else "")
        named = set(condition.values)
        if not condition.is_now:
            return None
        if named == {GRADUATE}:
            return False  # 학부생을 위한 서비스다
        if mine is None:
            return None
        if mine in named:
            return True
        # 휴학생이라도 다음 학기에 복학하면 재학생 자격으로 신청하는 공지가 많다
        only_the_other = named == ({ON_LEAVE} if mine == ENROLLED else set())
        excluded = condition.role is Role.EXCLUDE and named <= {ENROLLED, ON_LEAVE, GRADUATE}
        return False if only_the_other or excluded else None

    def _major_inside(self, names: tuple[str, ...]) -> bool | None:
        profile = self._profile
        if profile is None or not profile.department:
            return None
        if {profile.department, profile.college} & set(names):
            return True
        # 다전공으로도 되는지는 공지마다 다르다
        if {profile.second_department, profile.second_college} & set(names):
            return None
        return False

    def _by_old_analysis(self, who: EligibilityCriteria) -> Fit:
        """인용이 없는 예전 분석. 대학원 전용과 규칙이 학과 게시판에서 읽은 것만 가른다."""
        if who.grad_only:
            return Fit.NO
        profile = self._profile
        if profile is None:
            return Fit.CHECK
        if who.departments and profile.departments:
            if not set(profile.departments) & set(who.departments):
                return Fit.NO
        elif who.colleges and profile.colleges and not set(profile.colleges) & set(who.colleges):
            return Fit.NO
        return Fit.CHECK

    def is_for_my_grade(self, who: EligibilityCriteria) -> bool:
        """몇 학년에게만 주는 기회이고 내 학년이 거기 드는가."""
        named = [c for c in who.conditions if c.about is About.GRADE and c.role is Role.MUST]
        if not who.is_old_analysis:
            return any(len(c.values) < 4 and self._compare(c) is Fit.YES for c in named)
        grades = {str(g) for g in who.grades if g in (1, 2, 3, 4)}
        inside = self._grade_inside(grades, is_now=True)
        return 0 < len(grades) < 4 and inside is True

    def named_majors(self, who: EligibilityCriteria) -> set[str]:
        """대상으로 적힌 학과와 단과대학."""
        named = {
            value
            for c in who.conditions
            if c.about is About.MAJOR and c.role is Role.MUST
            for value in c.values
        }
        return named or {*who.departments, *who.colleges}

    def to_dict(self, who: EligibilityCriteria) -> dict[str, Any]:
        """상세의 `대상` 칸. 예전 분석도 같은 모양으로 준다."""
        if not who.is_old_analysis:
            blocks = [self._shown(who, name) for name in ("", *(p.name for p in who.programs))]
            programs = [b for b in blocks if b["conditions"] or b["exceptions"] or b["name"]]
        else:
            tags = [_shown_condition(Condition(text=t), Fit.CHECK) for t in who.tags]
            programs = [
                {
                    "name": "",
                    "benefit_text": "",
                    "open_to": "",
                    "fit": self._by_old_analysis(who).value,
                    "conditions": tags,
                    "exceptions": [],
                }
            ]
        return {
            "summary_text": who.summary_text,
            "programs": programs,
            "duties": [d.text for d in who.duties],
        }

    def _shown(self, who: EligibilityCriteria, name: str) -> dict[str, object]:
        """프로그램 하나의 칸. 이름이 빈 칸에는 모두에게 걸리는 조건을 한 번만 적는다."""
        own = [c for c in who.conditions if c.program == name]
        excused = self._is_excused(who, name)
        program = next((p for p in who.programs if p.name == name), Program(name))
        return {
            "name": name,
            "benefit_text": program.benefit_text,
            "open_to": "" if own else program.open_to,
            "fit": self.program(who, name).value,
            "conditions": [
                _shown_condition(c, self.condition(c, excused=excused))
                for c in own
                if c.role is not Role.EXCEPTION
            ],
            "exceptions": [c.text for c in own if c.role is Role.EXCEPTION],
        }


def _shown_condition(condition: Condition, fit: Fit) -> dict[str, object]:
    return {
        "text": condition.text,
        "role": condition.role.value,
        "fit": fit.value,
        "from_image": condition.from_image,
    }


_LATER = re.compile(
    r"진학|예정|되는|(?<![가-힣])새\s*(?:\d|학)|신학기|(?:신청|다음)\s*학기|입학|복학"
    r"|\d\s*-\s*\d\s*학기|학기\s*기준|\d\s*학기\s*(?:재학|등록)"
)


def talks_about_later(text: str) -> bool:
    """지금이 아니라 다음 학기나 진학한 뒤를 말하는가."""
    return bool(_LATER.search(text))


def known_majors(names: Iterable[str]) -> tuple[str, ...]:
    """우리 학교 학과와 단과대학 이름만. 하나라도 모르면 견줄 수 없으니 비운다."""
    found = tuple(dict.fromkeys(str(n).strip() for n in names))
    departments = {d for listed in COLLEGES_AND_DEPARTMENTS.values() for d in listed}
    return found if found and all(n in departments or n in _COLLEGES for n in found) else ()
