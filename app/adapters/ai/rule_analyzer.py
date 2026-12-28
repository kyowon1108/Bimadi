"""규칙 기반 한국어 공지·다중 마감·자격·목적 분석기 (API 키 미설정 시 기본 엔진)."""

from __future__ import annotations

import re
from datetime import date

from app.adapters.ai.grounding import GroundingValidator
from app.domain.departments import COLLEGE_OF_DEPARTMENT
from app.domain.earlier_reading import EarlierReading
from app.domain.notice import (
    DeadlineKind,
    DeadlineSpec,
    EligibilityCriteria,
    NoticePurpose,
)
from app.domain.written_date import BARE_DAY_ENDS
from app.ports.gateways import AnalysisResult, NoticeAIAnalyzer

_PURPOSE_RULES: tuple[tuple[NoticePurpose, tuple[str, ...]], ...] = (
    (NoticePurpose.MONEY, ("장학", "지원금", "장려금", "보조금", "등록금 지원", "장학금")),
    (NoticePurpose.CAREER, ("취업", "채용", "인턴", "현장실습", "직무", "설명회", "리크루팅")),
    (
        NoticePurpose.GLOBAL,
        ("교환학생", "어학", "글로벌", "해외", "유학", "토익", "국제교류", "파견"),
    ),
    (
        NoticePurpose.EXPERIENCE,
        (
            "공모전",
            "해커톤",
            "대회",
            "서포터즈",
            "봉사",
            "비교과",
            "참가자",
            "모집",
            "캠프",
            "동아리",
        ),
    ),
    (
        NoticePurpose.ACADEMIC,
        ("휴학", "복학", "수강신청", "다전공", "부전공", "졸업", "학사", "성적", "등록", "시험"),
    ),
)

# `2. 2차 신청자`의 2.2를 날짜로 읽지 않게 앞 번호를 뗀다. `12.24 개별 통보`는 날짜다
_NUMBERING = re.compile(
    r"((?:^|[|(])\W*)\d{1,2}\.\s+(?=\d{1,2}(?:차|기(?![한간준])|명(?!단)|개(?![별강])|회(?!의)|점(?!검)|%|학[년점]|과목))"
)


def _day(p: str, *, month: str = "") -> str:
    """연, 월, 일. 이름은 `p`로 시작한다. 뒤에 숫자나 시각이 이어지면 날짜가 아니다."""
    bare = rf"(?({p}m)|{BARE_DAY_ENDS})" if month else ""
    return (
        rf"(?:(?P<{p}y>20\d{{2}})\s*[년./-]\s*)?(?:(?P<{p}m>\d{{1,2}})\s*[월./-]\s*){month}"
        rf"(?P<{p}d>\d{{1,2}})(?!\d|\s*(?::\d|시)){bare}"
        r"\s*(?:일|\.)?(?:\s*\([월화수목금토일]\))?"
    )


def _time(p: str) -> str:
    return (
        rf"(?:\s*(?P<{p}h>\d{{1,2}}):(?P<{p}n>\d{{2}})(?!\d)"
        rf"|\s*(?P<{p}ap>오전|오후)?\s*(?P<{p}k>\d{{1,2}})\s*시(?!간)(?:\s*(?P<{p}q>\d{{1,2}})\s*분)?)?"
    )


_FULL_DATE = re.compile(_day("a") + _time("a"))
_RANGE_DATE = re.compile(
    _day("a") + _time("a") + r"\s*(?:~|∼|-|부터)\s*" + _day("b", month="?") + _time("b")
)
_UNTIL_TIME = re.compile(r"\s*(?:~|∼|-|부터)" + _time("b"))
_STARTS_ONLY = re.compile(r"\s*(?:~|∼|부터)")
_AMOUNT_RE = re.compile(r"((?:최대|연간|월)?\s*\d{1,4}(?:,\d{3})*\s*(?:만\s*원|만원|원))")
_URL_RE = re.compile(r"https?://[^\s<>\"')]+")
_GRADE_RE = re.compile(r"([1-4])\s*(?:[~-]\s*([1-4]))?\s*학년")


def _safe_date(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


class RuleBasedNoticeAnalyzer(NoticeAIAnalyzer):
    """정규식 문맥 기반으로 다중 마감, 근거 문장, 목적, 자격을 안정적으로 추출한다."""

    def __init__(self, validator: GroundingValidator | None = None) -> None:
        self._validator = validator or GroundingValidator()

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
        att_combined = "\n".join(txt for _, txt in (attachment_texts or []) if txt)
        full_text = "\n".join(part for part in (title, body_text, att_combined) if part)
        base_year = self._base_year(posted_at)
        base_month = self._base_month(posted_at)

        purpose = self._classify_purpose(title, board_label, body_text)
        deadlines = self._extract_deadlines(full_text, base_year, base_month)
        validated = self._validator.validate(deadlines, full_text)

        benefit = self._extract_benefit(full_text)
        eligibility = self._extract_eligibility(title, board_label, department, full_text)
        apply_method = self._extract_apply_method(full_text)
        apply_url = self._extract_apply_url(body_text)
        summary = self._make_summary(title, validated, benefit, body_text)
        confidence = 0.78 if validated else 0.52

        return AnalysisResult(
            purpose=purpose,
            summary=summary,
            benefit_text=benefit,
            apply_method=apply_method,
            apply_url=apply_url,
            eligibility=eligibility,
            deadlines=validated,
            confidence=confidence,
            source="rule",
        )

    def _base_year(self, posted_at: str) -> int:
        try:
            return int(posted_at[:4])
        except (ValueError, TypeError):
            return date.today().year

    def _base_month(self, posted_at: str) -> int:
        try:
            return int(posted_at[5:7])
        except (ValueError, TypeError):
            return date.today().month

    def _infer_year(self, raw_year: str | None, month: int, base_year: int, base_month: int) -> int:
        if raw_year:
            return int(raw_year)
        if base_month >= 10 and month <= 6:
            return base_year + 1
        return base_year

    def _classify_purpose(self, title: str, board_label: str, body: str) -> NoticePurpose:
        head = f"{title} {board_label}"
        for purpose, keywords in _PURPOSE_RULES:
            if any(kw in head for kw in keywords):
                return purpose
        snippet = body[:600]
        for purpose, keywords in _PURPOSE_RULES:
            if any(kw in snippet for kw in keywords):
                return purpose
        return NoticePurpose.LIFE

    def _extract_deadlines(
        self, full_text: str, base_year: int, base_month: int
    ) -> tuple[DeadlineSpec, ...]:
        found: list[DeadlineSpec] = []
        lines = [line.strip() for line in re.split(r"[\n;]", full_text) if line.strip()]
        for line in lines:
            if len(line) > 220:
                continue
            if not any(
                kw in line
                for kw in (
                    "마감",
                    "신청",
                    "접수",
                    "제출",
                    "기간",
                    "모집",
                    "공모",
                    "발표",
                    "선발",
                    "납부",
                    "행사",
                )
            ):
                continue

            kind, is_dept = self._line_kind(line)
            label = self._line_label(line, kind)

            text = _NUMBERING.sub(r"\1", line)
            starts_at: str | None = None
            ends_at: str | None = None
            if m := _RANGE_DATE.search(text):
                sm = int(m["am"])
                sy = self._infer_year(m["ay"], sm, base_year, base_month)
                em = int(m["bm"] or sm)
                if not m["ay"] and base_month <= 2 and em < sm:  # 1월 글의 `12.28 ~ 1.10`
                    sy = base_year - 1
                starts_at = _safe_date(sy, sm, int(m["ad"]))
                ends_at = _safe_date(self._infer_year(m["by"], em, sy, sm), em, int(m["bd"]))
                if starts_at and ends_at:
                    ends_at += self._clock(m, "b")
                else:
                    starts_at = ends_at = None
            if ends_at is None and (m := _FULL_DATE.search(text)):
                until = _UNTIL_TIME.match(text, m.end())
                same_day = until is not None and bool(until["bh"] or until["bk"])
                if same_day or not _STARTS_ONLY.match(text, m.end()):
                    month = int(m["am"])
                    year = self._infer_year(m["ay"], month, base_year, base_month)
                    ends_at = _safe_date(year, month, int(m["ad"]))
                    if ends_at:
                        # 행사는 시작하는 때, 신청은 끝나는 때를 적는다
                        closes = until is not None and same_day and kind is not DeadlineKind.EVENT
                        ends_at += self._clock(until, "b") if closes else self._clock(m, "a")
            if ends_at:
                found.append(
                    DeadlineSpec(
                        label=label,
                        kind=kind,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        is_dept_priority=is_dept,
                        evidence_quote=line,
                    )
                )
            if len(found) >= 8:
                break
        return tuple(found)

    @staticmethod
    def _clock(m: re.Match[str], p: str) -> str:
        """`THH:MM`. `5시까지`처럼 오전인지 오후인지 알 수 없으면 적지 않는다."""
        if m[f"{p}h"]:
            hour, minute = int(m[f"{p}h"]), int(m[f"{p}n"])
        elif m[f"{p}k"]:
            hour, minute = int(m[f"{p}k"]), int(m[f"{p}q"] or 0)
            half = m[f"{p}ap"]
            if half == "오후" and hour < 12:
                hour += 12
            elif half is None and hour < 8:
                return ""
        else:
            return ""
        if (hour, minute) == (24, 0):
            return "T23:59"
        return f"T{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else ""

    def _line_kind(self, line: str) -> tuple[DeadlineKind, bool]:
        if any(kw in line for kw in ("합격", "발표", "선정 결과", "결과 발표")):
            return DeadlineKind.RESULT, False
        if any(kw in line for kw in ("학과", "사무실", "서류 제출", "추천서")):
            return DeadlineKind.DOCUMENT, ("학과" in line or "사무실" in line)
        if any(kw in line for kw in ("신청", "접수", "지원", "모집", "등록", "응모", "마감")):
            return DeadlineKind.APPLY, False
        return DeadlineKind.EVENT, False

    def _line_label(self, line: str, kind: DeadlineKind) -> str:
        prefix = re.split(r"[:：]", line, maxsplit=1)[0].strip(" -•·[]")
        if 2 <= len(prefix) <= 22 and not re.search(r"\d{4}", prefix):
            return prefix
        return kind.label

    def _extract_benefit(self, text: str) -> str:
        match = _AMOUNT_RE.search(text)
        return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""

    def _extract_eligibility(
        self, title: str, board_label: str, department: str, full_text: str
    ) -> EligibilityCriteria:
        grad_only = "일반대학원" in board_label or (
            "대학원생" in title and "학부" not in title and "학부생" not in full_text[:300]
        )
        grades: set[int] = set()
        for m in _GRADE_RE.finditer(full_text[:800]):
            g1 = int(m.group(1))
            g2 = int(m.group(2)) if m.group(2) else g1
            for g in range(min(g1, g2), max(g1, g2) + 1):
                grades.add(g)

        depts: list[str] = []
        if department in COLLEGE_OF_DEPARTMENT:
            depts.append(department)
        colleges: list[str] = []
        if department in COLLEGE_OF_DEPARTMENT:
            colleges.append(COLLEGE_OF_DEPARTMENT[department])

        summary_bits: list[str] = []
        if grad_only:
            summary_bits.append("대학원생 전용")
        elif grades:
            ordered = sorted(grades)
            summary_bits.append(
                f"{ordered[0]}~{ordered[-1]}학년" if len(ordered) > 1 else f"{ordered[0]}학년"
            )
        if depts:
            summary_bits.append(depts[0])
        elif not grad_only:
            summary_bits.append("광운대 재학생")

        return EligibilityCriteria(
            grades=tuple(sorted(grades)),
            colleges=tuple(colleges),
            departments=tuple(depts),
            undergrad_only=not grad_only,
            grad_only=grad_only,
            summary_text=" · ".join(summary_bits),
        )

    def _extract_apply_method(self, full_text: str) -> str:
        for line in full_text.splitlines():
            if any(
                kw in line for kw in ("신청방법", "신청 방법", "접수방법", "제출방법", "지원방법")
            ):
                return line.strip()[:120]
        if "KLAS" in full_text.upper():
            return "KLAS 로그인 후 신청 메뉴 이용"
        return ""

    def _extract_apply_url(self, body_text: str) -> str:
        for match in _URL_RE.findall(body_text or ""):
            if not any(bad in match for bad in ("kw.ac.kr/ko/life/notice", "mailto:")):
                return match.rstrip(".,)")
        return ""

    def _make_summary(
        self, title: str, deadlines: tuple[DeadlineSpec, ...], benefit: str, body_text: str
    ) -> str:
        actionable = [d for d in deadlines if d.kind.is_actionable]
        if len(actionable) >= 2:
            first = actionable[0]
            return (
                f"대상별 마감 {len(actionable)}건 확인 필요 "
                f"({first.label} {first.ends_at[:10]} 등)."
            )
        if actionable:
            prefix = f"{benefit} · " if benefit else ""
            return f"{prefix}{actionable[0].label} {actionable[0].ends_at[:10]} 마감."
        if body_text.strip():
            first = re.sub(r"\s+", " ", body_text.strip())
            return first[:76] + ("..." if len(first) > 76 else "")
        return ""
