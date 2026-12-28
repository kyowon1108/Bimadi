"""마감이 누구의 날인지 이름과 근거에서 읽는다. 목록과 가이드가 함께 쓴다."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from app.domain.departments import COLLEGES_AND_DEPARTMENTS

if TYPE_CHECKING:
    from app.domain.notice import DeadlineSpec
    from app.domain.student import StudentProfile

_TO = r"\s*[~∼～–-]\s*"
_AND = r"\s*[·ㆍ‧・,/]\s*"
# `2~4`, `2학년~4`, `2~4(5)`, `건축5`. 괄호 안의 5는 5학년도 같은 날이라는 말이다
_SPAN = re.compile(rf"([1-6])(?:(?:\s*학년)?{_TO}([1-6]))?(?:\(([1-6])\))?")
_ONE = rf"[가-힣]{{0,6}}[1-6](?:(?:\s*학년)?{_TO}[1-6])?(?:\([1-6]\))?"
# `2~4·건축5학년`은 2, 3, 4, 5학년이다. 한 덩어리를 먼저 찾고 그 안에서 숫자를 읽는다
_GRADE_LABEL = re.compile(
    rf"(?<!\d)(?P<who>{_ONE}(?:{_AND}{_ONE})*)\s*학년(?!도)(?P<up>(?:\s*[12]\s*학기)?\s*이상)?"
)
_LAST_GRADE = 6
# `(인융·공과)`는 누구의 날인지 적은 괄호다. `2~4(5)학년`의 `(5)`는 학년이다
_GROUP = re.compile(r"\((?![1-6]\))((?:[^()]|\([^()]*\))+)\)")
# `수강 정정(매일 10~17시)`의 시각이 없으면 첫날 10시부터 끝날 17시까지 이어지는 것으로 읽힌다
DAILY_HOURS = re.compile(
    r"\s*\(((?:매일|평일|월\s*[~∼～–-]\s*금)[^()]*\d\s*(?:시|:\s*\d\d)[^()]*)\)\s*$"
)
_COLLEGE = re.compile(r"[가-힣]+대학(?![가-힣])")
_BELONGS = re.compile(r"[가-힣]+(?:대학|학과|학부)(?![가-힣])")
_FEW_PEOPLE = re.compile(r"창업휴학|군\s*입?\s*(?:대|영)?\s*휴학|질병|육아|임신|출산|외국인|유학생")
_RETURNING = re.compile(r"복학생")
# `1학년(신입·재학·복학생)`, `복학생·미신청자`는 돌아온 사람만의 날이 아니다
_WITH_OTHERS = re.compile(r"신입|재학|편입|미신청|전체")


def tight(text: str) -> str:
    """`수강 정정`과 `수강정정`은 같은 이름이다."""
    return re.sub(r"\s+", "", text)


def grades_in(label: str) -> set[int]:
    """글에 적힌 학년. `2~4·건축5학년`은 2, 3, 4, 5다."""
    found: set[int] = set()
    for said in _GRADE_LABEL.finditer(label):
        here: set[int] = set()
        for low, high, also in _SPAN.findall(said["who"]):
            here |= set(range(int(low), int(high or low) + 1)) | ({int(also)} if also else set())
        found |= set(range(min(here), _LAST_GRADE + 1)) if said["up"] and here else here
    return found


def some_grades(label: str) -> str:
    """몇 학년만의 날이면 `1학년`, `2~4학년`. 모두의 날이거나 학년이 없으면 빈 글자다.

    `2~4학년(건축학과 5학년)`처럼 함께 적은 5학년은 한 학과의 일이라 뺀다.
    """
    said = grades_in(label)
    grades = sorted(g for g in said if g <= 4) or sorted(said)
    if not grades or grades == [1, 2, 3, 4]:
        return ""
    if len(grades) > 1 and grades[-1] - grades[0] == len(grades) - 1:
        return f"{grades[0]}~{grades[-1]}학년"
    return f"{', '.join(map(str, grades))}학년"


def label_fits_grade(label: str, grade: int) -> bool:
    """마감 이름에 학년이 적혀 있으면 내 학년이 들어가는지 본다. 모르면 맞는 것으로 둔다.

    5는 초과 학기와 졸업 유예다. 5학년이 따로 적혀 있지 않으면 4학년의 날을 본다.
    """
    said = grades_in(label)
    if not said or grade < 1:
        return True
    return grade in said or (grade > 4 and 4 in said)


def is_for(deadline: DeadlineSpec, names: Collection[str]) -> bool:
    """마감 이름이나 근거에 내 학과나 단과대학이 적혀 있는가.

    `공과대학`은 `전자정보공과대학`이 아니다. 갈린 두 날에 모두 붙는 `2~4학년(건축학과 5학년)`의
    괄호는 건축학과의 날이라는 말이 아니다. 5학년도 제 단과대학의 날에 신청한다.
    """
    said = f"{_without_joined(deadline.label)} {_without_joined(deadline.evidence_quote)}"
    return any(name and re.search(f"(?<![가-힣]){re.escape(name)}", said) for name in names)


def is_for_few(label: str) -> bool:
    """몇 사람에게만 해당하는 마감인가. 모두에게 해당하는 마감이 있으면 그것을 앞에 보인다."""
    if _FEW_PEOPLE.search(label):
        return True
    return bool(_RETURNING.search(label)) and _WITH_OTHERS.search(label) is None


def my_names(days: Sequence[DeadlineSpec], student: StudentProfile) -> tuple[str, ...]:
    """이 공지에서 내 것으로 볼 이름. 주전공이 적힌 날이 있거나 단과대학마다 갈렸으면 주전공만 본다.

    수강신청처럼 단과대학마다 갈린 날은 주전공이 정한다. 다전공의 날이 내 날이 되면 안 된다.
    """
    main = tuple(name for name in (student.department, student.college) if name)
    if any(is_for(d, main) for d in days) or (main and _are_split(days)):
        return main
    return (*student.departments, *student.colleges)


def without_group(label: str) -> str:
    return _GROUP.sub("", label).strip()


def grade_name(label: str) -> str:
    """이름에 적힌 학년만. `공과·경영대 2~4학년(건축학과 5학년) 수강신청`에서 `2~4학년`이다."""
    said = _GRADE_LABEL.search(label)
    return said.group().strip() if said else ""


def same_application(one: str, other: str) -> bool:
    """누구의 날인지 빼면 같은 이름인가. `2~4·건축5학년 신청`과 `2~4학년 신청`은 같은 신청이다."""

    def plain(label: str) -> str:
        return tight(_GRADE_LABEL.sub("", _GROUP.sub("", label)))

    return plain(one) == plain(other)


def is_same_turn(one: DeadlineSpec, other: DeadlineSpec) -> bool:
    """같은 신청을 단과대학마다 나눈 날인가.

    공지를 읽을 때마다 단과대학을 적는 자리가 다르다(`공과·경영대 2~4학년 수강신청`).
    이름이 달라도 학년과 끝말이 같고 근거에 적힌 단과대학이 겹치지 않으면 나눈 날이다.
    """
    if same_application(one.label, other.label):
        return True
    here, there = (set(_COLLEGE.findall(d.evidence_quote)) for d in (one, other))
    if not here or not there or here & there:
        return False
    mine, theirs = grades_in(one.label), grades_in(other.label)
    if (mine or theirs) and not mine & theirs:
        return False
    ends = [_last_word(d.label) for d in (one, other)]
    # `2~4학년 인융·공과`처럼 이름이 단과대학으로 끝나면 견줄 끝말이 없다
    return ends[0] == ends[1] or (_names_only(ends[0], here) and _names_only(ends[1], there))


def _shortens(part: str, college: str) -> bool:
    letters = iter(college)
    return len(part) > 1 and all(letter in letters for letter in part)


def _names_only(text: str, colleges: Collection[str]) -> bool:
    """`인융·공과`가 근거에 적힌 단과대학을 줄인 말뿐인가. `1차`, `서류`는 아니다."""
    return all(any(_shortens(p, c) for c in colleges) for p in re.split(r"[·ㆍ‧・,/]", text))


def _are_split(days: Sequence[DeadlineSpec]) -> bool:
    """단과대학마다 갈린 날이 있는가. 그 가운데 내 주전공이 없으면 어느 날이 내 날인지 모른다."""
    return any(
        whose(one) != whose(other)
        and is_same_turn(one, other)
        and _COLLEGE.search(f"{whose(one)} {whose(other)}")
        for i, one in enumerate(days)
        for other in days[i + 1 :]
    )


def _without_joined(text: str) -> str:
    """함께 신청하는 학년을 적은 괄호를 뺀다. `2~4학년(건축학과 5학년)`은 `2~4학년`이다."""
    if not grades_in(without_group(text)):
        return text
    return _GROUP.sub(lambda g: "" if grades_in(g[1]) else g[0], text)


def _people_in(label: str) -> set[str]:
    """이름에 적힌 단과대학과 학과. `공과`, `경영대`, `인융`은 줄인 단과대학이다."""
    said = _without_joined(label)
    short = {
        college
        for part in re.split(r"[^가-힣]+", said)
        for college in COLLEGES_AND_DEPARTMENTS
        if part[:1] == college[0] and _shortens(part, college)
    }
    return short | set(_BELONGS.findall(said))


_FEW = "일부"


@dataclass(frozen=True, slots=True)
class Who:
    """누구의 날인가. 셋 다 비었으면 모두의 날이거나 적혀 있지 않은 것이다."""

    grades: str = ""  # `2~4학년`
    is_few: bool = False  # 외국인, 군휴학처럼 몇 사람만의 날
    colleges: frozenset[str] = frozenset()  # 단과대학과 학과

    @classmethod
    def named(cls, label: str) -> Who:
        """이름에 적힌 것만 읽는다."""
        return cls(some_grades(label), is_for_few(label), frozenset(_people_in(label)))

    @classmethod
    def of(cls, words: Collection[str]) -> Who:
        """적어 둔 말(`words`)에서 되살린다."""
        grades = next((w for w in words if grades_in(w)), "")
        rest = frozenset(w for w in words if w not in (grades, _FEW))
        return cls(grades, _FEW in words, rest)

    @property
    def words(self) -> tuple[str, ...]:
        few = _FEW if self.is_few else ""
        return tuple(w for w in (self.grades, few, *sorted(self.colleges)) if w)

    def is_alike_but_for_college(self, other: Who) -> bool:
        return (self.grades, self.is_few) == (other.grades, other.is_few)

    def covers(self, other: Who) -> bool:
        """`other`의 사람들이 모두 이 날의 사람인가. 한쪽만 단과대학을 말하면 모르는 것이다."""
        return (
            self.is_alike_but_for_college(other)
            and bool(self.colleges) == bool(other.colleges)
            and other.colleges <= self.colleges
        )

    def is_part_of(self, other: Who) -> bool:
        return self.is_alike_but_for_college(other) and bool(self.colleges & other.colleges)

    def is_apart_from(self, other: Who) -> bool:
        """둘 다 단과대학을 말하는데 겹치지 않는가."""
        named = bool(self.colleges and other.colleges)
        return named and self.colleges.isdisjoint(other.colleges)


def who_is_it_for(deadline: DeadlineSpec, days: Sequence[DeadlineSpec]) -> Who:
    """이 날이 누구의 것인가. `days`는 그 공지의 모든 날이다.

    단과대학마다 갈린 날이면 근거에 적힌 단과대학까지 본다. 갈리지 않았으면 근거의 단과대학은
    서류를 낼 곳일 수 있다.
    """
    said, quoted = Who.named(deadline.label), _colleges_quoted(deadline)
    if any(others.isdisjoint(quoted) for d in days if (others := _colleges_quoted(d))):
        return Who(said.grades, said.is_few, said.colleges | quoted)
    return said


def is_same_people(label: str, deadline: DeadlineSpec, days: Sequence[DeadlineSpec]) -> bool:
    """`label`이라는 이름으로 등록한 날을 이 날로 읽어도 되는가. `days`는 그 공지의 모든 날이다.

    학년이 다르거나, 한쪽만 몇 사람의 날이거나, 단과대학과 학과가 다르면 안 된다. 갈린 날인데
    이름에 단과대학이 없으면 누구의 날을 등록했는지 모르므로 안 된다.
    """
    return who_is_it_for(deadline, days).covers(Who.named(label))


def _colleges_quoted(deadline: DeadlineSpec) -> set[str]:
    return set(_COLLEGE.findall(deadline.evidence_quote))


def names_people(label: str) -> bool:
    """이름에 단과대학이나 학과가 적혀 있는가."""
    return bool(_people_in(label))


def leaves_out_college(label: str, deadline: DeadlineSpec) -> bool:
    """이 날과 학년은 같은데 이름에 단과대학이나 학과가 적혀 있지 않은가."""
    mine = Who.named(label)
    return mine.is_alike_but_for_college(Who.named(deadline.label)) and not mine.colleges


def _last_word(label: str) -> str:
    return without_group(label).rpartition(" ")[2]


def whose(deadline: DeadlineSpec) -> str:
    """갈린 날이 누구의 것인가. 이름의 괄호, 근거에 적힌 단과대학, 이름 차례로 본다."""
    group = _GROUP.search(DAILY_HOURS.sub("", deadline.label))
    # `2~4학년(건축학과 5학년)`의 괄호는 함께 신청하는 학년이다
    if group and not (grades_in(group.group(1)) and grades_in(without_group(deadline.label))):
        return group.group(1)
    return ", ".join(dict.fromkeys(_COLLEGE.findall(deadline.evidence_quote))) or deadline.label


def is_others_turn(
    deadline: DeadlineSpec, days: Sequence[DeadlineSpec], names: Collection[str], now: datetime
) -> bool:
    """같은 신청의 내 날은 이미 지났고, 이 날은 다른 단과대학이나 학과의 것인가."""
    if is_for(deadline, names):
        return False
    if _BELONGS.search(f"{deadline.label} {deadline.evidence_quote}") is None:
        return False
    return any(
        is_for(d, names)
        and is_same_turn(d, deadline)
        and (end := d.parse_end_datetime()) is not None
        and end < now
        for d in days
    )
