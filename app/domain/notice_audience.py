"""학생에게 온 공지인가. 교직원만의 공지와 외국인 전용 공지는 찾거나 그 게시판을 열 때만 보인다."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.domain.eligibility import Role

if TYPE_CHECKING:
    from app.domain.notice import Notice

_HIRING = re.compile(
    r"(?:기간제|계약직|정규직|교직원|직원|조교)[가-힣\s()]{0,12}채용|초빙(?!\s*(?:특강|강연))"
    r"|계약직원\s*모집|교수\s*(?:모집|채용)|강사\s*채용"
)
# 학과와 취업 게시판의 `신입직원 채용`은 학생에게 알리는 바깥 회사의 일자리다
_MAIN_BOARD = "kw-notice"
_OWN_HIRING = re.compile(r"광운|교학팀|산학협력단|사업단|조교\s*채용")
# `국립외교원`, `교원자격`, `예비 교원`, 회사 이름 `[교원]`은 교원을 부르는 말이 아니다
_STAFF = re.compile(
    r"(?<!예비 )(?<![가-힣])(?:(?:신임|전임|퇴직|겸임|소속|참여)\s*)?"
    r"교원(?!\s*(?:자격|양성|임용|그룹|투어|\]|의?\s*추천|과목|1인))"
    r"|교강사|교수자|강사료"
)
_STUDENT = re.compile(
    r"(?:학생|학부생|대학원생|재학|재적)"
    r"(?!생?\s*(?:은\s*)?(?:해당\s*없음|대상\s*아님|(?:(?:지원|신청|참여)\s*)?불가|제외))"
    r"|학부연구생|자녀|학번|학년(?!도)|멘티"
)
# `외국인투자기업`은 사람을 가리키는 말이 아니다
_FOREIGN_ONLY = re.compile(r"(?:외국인(?!\s*투자)|유학생)(?!.*(?:제외|포함|무관|가능))")
# `한국인, 외국인 학생`과 `브루나이 기준 외국인`에는 한국 학생이 들어 있고,
# `외국인 유학생은 TOPIK 4급`은 그 사람들에게만 더 붙는 조건이다
_KOREANS = (
    r"(?:한국인|한국\s*학생|내국인|대한민국\s*국적자?)"
    r"(?!\s*(?:[와과]\s|배우자|친구|부모))"
    r"(?![^,.]{0,16}(?:불가|제외|아닌|아님|않|없|안\s*됨))"
    r"(?!\s*[가-힣]{0,4}[은는]\s*(?:별도|따로))"
)
_NAMES_KOREANS = re.compile(_KOREANS)
_HELPS_FOREIGNERS = (
    r"(?:외국인|유학생|외국인\s*학생)(?:에게|을|를)\s[^,.]{0,14}(?:가르|돕|도울|도와)"
)
_OPENS_TO_KOREANS = re.compile(rf"{_KOREANS}|{_HELPS_FOREIGNERS}")
_KOREANS_TOO = re.compile(
    rf"{_KOREANS}"
    r"|국적\s*무관|(?<![가-힣])내\s*(?:[·ㆍ・,/]\s*)?외국인|기준\s*외국인|(?:외국인|유학생|외국인\s*학생)은\s"
    r"|유학생[^,.]{0,8}(?:멘토(?!링)|도우미|버디|교류|파견)"
    rf"|{_HELPS_FOREIGNERS}"
)

# 외국인이나 유학생이라는 말이 있어도 한국 학생을 부르는 제목.
# 밖으로 나가는 유학생, 유학생을 돕는 사람, 외국인과 함께하는 행사다.
# `외국인 튜터 모집`은 외국인을 뽑는다
_TITLE_CALLS_KOREANS = re.compile(
    rf"{_KOREANS}"
    r"|(?:국비|해외|(?<!외국인)(?<!외국인\s)연구)\s*유학생|유학생\s*교류\s*사업|외국인\s*(?:관광객|투어\s*가이드)"
    r"|유학생\s*(?:한국어\s*)?(?:멘토(?!링)|도우미|버디)"
    r"|위한\s[^()]{0,12}(?:튜터|멘토|버디|도우미)(?!링)"
    r"|(?:외국인|유학생)\s*(?:학생|친구)?[와과]\s*함께"
)
# `멘토단과 함께하는 유학생 나들이`, `멘토 매칭 신청`, `(유학생 대상)`은 다시 유학생이 받는 것이다
_FOREIGNERS_AFTER_ALL = re.compile(
    r"함께\s*하는\s*(?:[^()]{0,16}\s)?(?:외국인\s*)?유학생"
    r"|위한\s[^()]{0,12}(?:멘토|튜터|버디|도우미)\s*(?:매칭|배정|연결)\s*신청"
    r"|(?:참가|참여)\s*(?:외국인\s*)?유학생"
    r"|(?<!국비)(?<!국비\s)(?<!해외)(?<!해외\s)유학생\s*대상\s*[)\]]"
)
_CALLS_HELPERS = re.compile(r"(?:멘토|튜터|버디|도우미)\s*단?\s*모집")


def is_for_staff(notice: Notice) -> bool:
    """교직원을 뽑거나 교직원만 신청하는 공지인가. 학생도 되면 아니다."""
    title = notice.title
    if _HIRING.search(title):
        return notice.source_board == _MAIN_BOARD or bool(_OWN_HIRING.search(title))
    if _STAFF.search(title) and not _STUDENT.search(title):
        return True
    must = [c.text for c in notice.eligibility.conditions if c.role is Role.MUST and not c.program]
    asks_staff = any(_STAFF.search(text) for text in must)
    return asks_staff and not any(_STUDENT.search(text) for text in must)


def _title_calls_koreans(title: str) -> bool:
    if _FOREIGNERS_AFTER_ALL.search(title) and not _CALLS_HELPERS.search(title):
        return bool(_NAMES_KOREANS.search(title))
    return bool(_TITLE_CALLS_KOREANS.search(title))


def is_for_foreigners(notice: Notice) -> bool:
    """외국인 학생만 신청하는 공지인가. 외국인을 막거나 함께 받는다는 조건은 세지 않는다."""
    title, who = notice.title, notice.eligibility
    if _FOREIGN_ONLY.search(title):
        if _title_calls_koreans(title):
            return False  # 조건의 `유학생에게 가르칠 학생`이 다시 숨기지 않게 한다
        # `유학생 멘토단` 모집의 본문에 `외국인, 내국인 포함`이라고 적혀 있곤 한다
        opened = (c.text for c in who.conditions if c.role is not Role.EXCLUDE and not c.program)
        return not any(_OPENS_TO_KOREANS.search(text) for text in opened)
    must = [c.text for c in who.conditions if c.role is Role.MUST and not c.program]
    said = must if who.conditions else who.tags  # 예전 분석에는 조건이 없다
    return any(_FOREIGN_ONLY.search(text) and not _KOREANS_TOO.search(text) for text in said)


def is_for_most_students(notice: Notice) -> bool:
    return not is_for_staff(notice) and not is_for_foreigners(notice)
