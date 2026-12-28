"""질문의 분류와 제목에 맞는 관련 공지 규칙(`NoticeRule`) 목록과 조회 함수."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.domain.related_notice_rules import (
    DEFAULT_EXCLUDED,
    EXTERNAL_SCHOLARSHIP_EXCLUDED,
    SCHOLARSHIP_EXCLUDED,
    WORK_STUDY_QUESTION,
    CategoryNoticeRules,
    EnrollmentCategoryRules,
    NoticeQueryRule,
    NoticeRule,
    ScholarshipCategoryRules,
    default_words_from_links,
    named_scholar_rule,
)

_EXCHANGE_EXCLUDED = (*DEFAULT_EXCLUDED, "정부초청", "정부초정")
_DORM_EXCLUDED = (*DEFAULT_EXCLUDED, "장학생", "장학금", "장학재단")
_GRAD_GENERAL_EXCLUDED = (
    *DEFAULT_EXCLUDED,
    "졸업연기",
    "졸업유예",
    "조기졸업",
    "졸업생",
    "취업",
    "채용",
)
_MULTI_MAJOR_EXCLUDED = (*DEFAULT_EXCLUDED, "수강신청", "자율전공")
_SEASON_EXCHANGE_EXCLUDED = (*DEFAULT_EXCLUDED, "해외", "외국인", "1학기", "2학기")
_TUITION_CARRYOVER_EXCLUDED = (*DEFAULT_EXCLUDED, "등록금 반환", "등록금 환불")
_EMPTY_RULE = NoticeRule()


def _q(
    include: tuple[str, ...],
    pattern: str | None = None,
    exclude: tuple[str, ...] = DEFAULT_EXCLUDED,
) -> NoticeQueryRule:
    return NoticeQueryRule(
        rule=NoticeRule(include=include, exclude=exclude),
        pattern=re.compile(pattern) if pattern is not None else None,
    )


_SCHOLARSHIP_RULES: tuple[NoticeQueryRule, ...] = (
    _q(("다자녀", "국가장학금"), r"다자녀", SCHOLARSHIP_EXCLUDED),
    _q(("국가장학금",), r"국가장학|국장", SCHOLARSHIP_EXCLUDED),
    _q(("국가근로", "근로장학"), WORK_STUDY_QUESTION.pattern, SCHOLARSHIP_EXCLUDED),
    _q(("분납", "분할", "등록금 납부"), r"분할|분납"),
    _q(
        ("외부장학", "교외장학", "재단", "총동문회 장학"),
        r"^(?!.*교내장학).*(?:외부장학|교외장학)",
        EXTERNAL_SCHOLARSHIP_EXCLUDED,
    ),
    _q(
        ("화도", "동해장학", "성적우수", "프론티어"),
        r"성적.*화도|화도.*성적",
        SCHOLARSHIP_EXCLUDED,
    ),
    _q(("화도", "동해장학"), r"화도|동해", SCHOLARSHIP_EXCLUDED),
    _q(("화도", "동해장학", "국가장학금"), r"가계곤란", SCHOLARSHIP_EXCLUDED),
    _q(("성적우수", "프론티어"), r"성적장학|프론티어", SCHOLARSHIP_EXCLUDED),
    *(
        named_scholar_rule(name)
        for name in (
            "교수상조회",
            "해동",
            "한국지도자",
            "운해",
            "보훈",
            "가족장학",
            "재난장학",
            "체육특기",
            "교직원",
        )
    ),
    _q(("총동문회 장학", "총동문회장학"), r"총동문회", SCHOLARSHIP_EXCLUDED),
    _q(("마이크로모듈",), r"마이크로모듈", (*SCHOLARSHIP_EXCLUDED, "교과목")),
    _q(("장애",), r"장애", (*SCHOLARSHIP_EXCLUDED, "지원실")),
    _q(("국가고시", "고시장학"), r"국가고시", SCHOLARSHIP_EXCLUDED),
    _q(("신입생 장학", "신입생장학"), r"신입생", SCHOLARSHIP_EXCLUDED),
    _q(
        ("유학생", "외국인"),
        r"유학생",
        (*SCHOLARSHIP_EXCLUDED, "기숙사", "생활관", "빛솔재"),
    ),
    _q(("봉사장학",), r"학생회", SCHOLARSHIP_EXCLUDED),
)

RELATED_NOTICE_RULES: tuple[CategoryNoticeRules, ...] = (
    ScholarshipCategoryRules(category="장학", rules=_SCHOLARSHIP_RULES),
    EnrollmentCategoryRules(category="수강신청"),
    CategoryNoticeRules(
        category="학적변동",
        rules=(
            _q(("재입학",), r"재입학"),
            _q(("예비군",), r"예비군"),
            _q(("복학",), r"복학"),
            _q(("휴학",), r"휴학"),
            _q(("자퇴",), r"자퇴"),
            _q(("유급",), r"유급"),
            NoticeQueryRule(_EMPTY_RULE),
        ),
    ),
    CategoryNoticeRules(
        category="졸업",
        rules=(
            _q(("졸업연기", "졸업유예"), r"유예|연기"),
            _q(("조기졸업",), r"조기졸업"),
            _q(("졸업",), None, _GRAD_GENERAL_EXCLUDED),
        ),
    ),
    CategoryNoticeRules(
        category="등록·등록금",
        rules=(
            _q(("학자금", "등록금 납부"), r"대출"),
            _q(("분납", "분할", "등록금 납부"), r"나눠서|분할|분납"),
            _q(("등록금 반환", "등록금 환불"), r"돌려|환불|반환"),
            _q(("등록금 이월", "군휴학 등록금"), r"이월|이미 낸", _TUITION_CARRYOVER_EXCLUDED),
            _q(("등록금 납부", "등록금 수납"), r"안 내도"),
            _q(("등록금 반환", "등록금 환불"), r"휴학|자퇴|유급"),
            NoticeQueryRule(_EMPTY_RULE, re.compile(r"증명서|재입학")),
            _q(("등록금 납부", "등록금 수납")),
        ),
    ),
    CategoryNoticeRules(
        category="다전공",
        rules=(
            _q(("졸업연기", "졸업유예"), r"졸업유예"),
            _q(("다전공", "마이크로전공"), r"마이크로", _MULTI_MAJOR_EXCLUDED),
            _q(("다전공", "연계전공"), r"연계전공", _MULTI_MAJOR_EXCLUDED),
            _q(("다전공", "융합전공", "학생설계"), r"학생설계", _MULTI_MAJOR_EXCLUDED),
            _q(("다전공", "복수전공", "부전공"), None, _MULTI_MAJOR_EXCLUDED),
        ),
    ),
    CategoryNoticeRules(
        category="전과·전공배정",
        apply_without_default_links=True,
        rules=(
            _q(("자율전공", "주전공"), r"자율전공"),
            _q(("세부전공", "전공변경"), r"세부전공|전공변경"),
            _q(("전과",), r"전과"),
            NoticeQueryRule(_EMPTY_RULE),
        ),
    ),
    CategoryNoticeRules(
        category="계절학기",
        rules=(
            _q(("학점교류",), r"학점교류|타\s*대학", _SEASON_EXCHANGE_EXCLUDED),
            _q(("계절", "여름학기", "겨울학기")),
        ),
    ),
    CategoryNoticeRules(
        category="학점교류·교환학생",
        rules=(
            _q(("학점교류",), r"학점교류|협약대학", _EXCHANGE_EXCLUDED),
            _q(("단기연수", "어학연수"), r"단기연수|어학연수", _EXCHANGE_EXCLUDED),
            _q(("교환학생",), None, _EXCHANGE_EXCLUDED),
        ),
    ),
    CategoryNoticeRules(
        category="기숙사",
        rules=(
            _q(("주거안정장학",), r"주거안정장학"),
            _q(("기숙사", "생활관", "행복기숙사"), None, _DORM_EXCLUDED),
        ),
    ),
    CategoryNoticeRules(
        category="진로·취업",
        rules=(
            _q(("현장실습",), r"현장실습"),
            _q(("취업상담", "진로상담"), r"취업상담"),
            _q(("이력서", "취업클리닉"), r"이력서"),
            _q(("취업박람회", "채용박람회"), r"박람회"),
            _q(("국민취업지원",), r"국민취업지원"),
            _q(("역량검사", "잡다"), r"역량검사|잡다"),
            NoticeQueryRule(_EMPTY_RULE),
        ),
    ),
    CategoryNoticeRules(
        category="병무·예비군",
        rules=(
            _q(("군 이러닝", "군 복무"), r"이러닝"),
            _q(("입영",), r"입영연기"),
            _q(("예비군",)),
        ),
    ),
    CategoryNoticeRules(
        category="동아리·학생자치",
        rules=(
            _q(("사회봉사단",), r"사회봉사단"),
            _q(("중앙동아리", "총동아리"), r"동아리"),
            _q(("귀향",), r"귀향버스"),
            _q(("총학생회",), r"집행위원"),
            NoticeQueryRule(_EMPTY_RULE),
        ),
    ),
)

_RULES_BY_CATEGORY: dict[str, CategoryNoticeRules] = {
    entry.category: entry for entry in RELATED_NOTICE_RULES
}


def notice_rule_for(
    category: str,
    title: str,
    default_links: Sequence[dict[str, str]],
    kinds: Sequence[str] = (),
    *,
    has_links: bool = True,
) -> NoticeRule:
    """질문의 상황과 맞는 `NoticeRule` 하나를 고른다. 따로 정한 것이 없으면 분류의 것을 쓴다."""
    entry = _RULES_BY_CATEGORY.get(category)
    if entry is not None:
        return entry.resolve(title, default_links, kinds, has_links=has_links)
    if kinds:
        return NoticeRule(include=tuple(kinds), exclude=DEFAULT_EXCLUDED)
    return NoticeRule(include=default_words_from_links(default_links), exclude=DEFAULT_EXCLUDED)


def question_notice_queries(
    category: str,
    title: str,
    default_links: list[dict[str, str]],
    kinds: Sequence[str],
    *,
    has_links: bool,
) -> list[dict[str, str]]:
    """질문의 세부 상황에 맞는 공지 검색어를 돌려준다."""
    return notice_rule_for(category, title, default_links, kinds, has_links=has_links).queries()


def notice_suits_question(category: str, q_title: str, title: str, words: Sequence[str]) -> bool:
    """찾는 말에 걸린 공지를 다른 규칙으로 다시 자르지 않고 같은 `NoticeRule`로 판정한다."""
    if not words:
        return False
    rule = notice_rule_for(category, q_title, [{"q": word} for word in words], (), has_links=True)
    return rule.matches(title)
