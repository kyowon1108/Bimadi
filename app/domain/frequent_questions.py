"""가이드 첫 화면의 자주 찾는 질문 후보를 고르는 규칙."""

from __future__ import annotations

from collections.abc import Mapping

FREQUENT_LIMIT = 3
PER_TOPIC_LIMIT = 2

LEAVE_ONLY_QUESTIONS: frozenset[str] = frozenset(
    {
        "status-return-apply",
        "status-after-return",
        "status-return-after-military",
        "status-return-types",
        "enroll-returning-student",
    }
)

ENROLLED_ONLY_QUESTIONS: frozenset[str] = frozenset(
    {
        "status-leave-how-to-apply",
        "status-leave-first-semester",
    }
)

QUESTIONS_BY_GRADE: Mapping[int, tuple[str, ...]] = {
    1: (
        "enroll-freshman-section",
        "multi-mandatory-exceptions",
        "grad-liberal-arts-2025-2026",
        "transfer-dept-major-assignment",
    ),
    2: (
        "multi-apply-eligibility",
        "transfer-eligibility",
        "exchange-outbound-eligibility",
    ),
    3: (
        "career-internship-apply-contact",
        "multi-double-credits",
        "exchange-outbound-eligibility",
    ),
    4: (
        "grad-requirements-overview",
        "grad-deferral-eligibility",
        "class-early-employment",
    ),
    5: (
        "grad-requirements-overview",
        "grad-deferral-eligibility",
        "class-early-employment",
    ),
}

QUESTIONS_BY_SEASON: Mapping[str, tuple[str, ...]] = {
    "prep": (
        "scholar-national-type1-income",
        "tuition-installment",
        "enroll-max-credits",
        "multi-apply-eligibility",
        "status-leave-how-to-apply",
        "grade-retake-eligibility",
        "dorm-apply-how",
    ),
    "open": (
        "enroll-change-period",
        "enroll-closed-course-change",
        "class-official-absence",
        "scholar-national-payment-method",
        "library-loan-limit",
        "tuition-refund-schedule",
    ),
    "mid": (
        "grade-course-drop",
        "class-official-absence",
        "season-max-credits",
        "transfer-free-major-assignment",
        "scholar-merit-criteria",
        "multi-double-credits",
    ),
    "end": (
        "grade-transcript-issue",
        "grade-appeal",
        "scholar-national-type1-income",
        "scholar-work-study",
        "season-max-credits",
        "status-leave-how-to-apply",
    ),
}

FALLBACK_QUESTIONS: tuple[str, ...] = (
    "scholar-national-type1-income",
    "enroll-max-credits",
    "grade-retake-eligibility",
    "multi-apply-eligibility",
    "grad-requirements-overview",
    "tuition-installment",
    "career-internship-apply-contact",
    "dorm-apply-how",
    "library-loan-limit",
)

ALL_FREQUENT_CANDIDATES: frozenset[str] = frozenset(
    {
        *LEAVE_ONLY_QUESTIONS,
        *ENROLLED_ONLY_QUESTIONS,
        "scholar-leave-carryover",
        "season-leave-student",
        "status-leave-limit",
        *(qid for qs in QUESTIONS_BY_GRADE.values() for qid in qs),
        *(qid for qs in QUESTIONS_BY_SEASON.values() for qid in qs),
        *FALLBACK_QUESTIONS,
    }
)


def season_of(month: int) -> str:
    if month in (1, 2, 8):
        return "prep"
    if month in (3, 9):
        return "open"
    if month in (4, 5, 10, 11):
        return "mid"
    return "end"


def frequent_candidates(enrollment: str, grade: int, month: int) -> list[str]:
    """학생의 재학 상태와 학년, 지금 철에 맞는 자주 찾는 질문 후보 순서."""
    by_grade = list(QUESTIONS_BY_GRADE.get(min(grade, 5), ()))
    by_season = list(QUESTIONS_BY_SEASON[season_of(month)])
    if enrollment == "leave":
        head = [
            "status-after-return",
            "status-return-after-military",
            "enroll-returning-student",
            "scholar-leave-carryover",
            *by_grade[:1],
            "season-leave-student",
            "status-leave-limit",
        ]
        skip = ENROLLED_ONLY_QUESTIONS
    elif enrollment == "enrolled":
        head = [*by_grade[:2], *by_season[:3], *by_grade[2:]]
        skip = LEAVE_ONLY_QUESTIONS
    else:
        head = [*by_season[:3], *by_grade[:2], "status-after-return"]
        skip = frozenset()
    ordered = dict.fromkeys([*head, *by_season, *by_grade, *FALLBACK_QUESTIONS])
    return [qid for qid in ordered if qid not in skip]
