"""다전공으로 고를 수 있는 것.

학교의 `다전공 이수제도 안내`(bachelor_info11.jsp)와 KLAS의 학과 목록을 2026-12-27에
보고 옮겼다. 학과 이름은 `departments.py`에 있다. 이름을 바꾸면 이미 고른 사람의 값도 옮겨야 한다.
"""

from __future__ import annotations

import re

from app.domain.departments import COLLEGE_OF_DEPARTMENT, COLLEGES_AND_DEPARTMENTS

# 신입생을 뽑지 않고 다전공으로만 갈 수 있는 학과
ONLY_AS_SECOND = ("지능형로봇학과", "글로벌지속가능융합학과", "디지털경제융합학과")

LINKED = (
    "사회복지학",
    "건설금융",
    "경영분석",
    "경찰학·범죄학",
    "금융공학 및 핀테크",
    "리더십코칭",
    "모바일로봇",
    "미디어콘텐츠",
    "빅데이터",
    "사물인터넷",
    "스타트업",
    "스포츠빅데이터",
    "시스템반도체",
    "실감미디어",
    "언어빅데이터",
    "엔터테인먼트경영",
    "영어정보콘텐츠",
    "융합소프트웨어",
    "인공지능반도체",
    "정보보호",
    "휴머노이드",
    "AIoT",
    "AI융합",
    "Bio-Health-Care",
    "OTT미디어프로듀싱",
    "VR/AR",
)

MICRO = (
    "첨단스마트센서",
    "지능형통신",
    "미래자동차",
    "전력시스템",
    "지능형센서",
    "첨단반도체",
    "첨단신소재",
    "반도체디지털설계",
    "인공지능융합시스템",
    "소프트웨어개발",
    "지능형인터랙션",
    "로봇공학",
    "스마트빌딩",
    "건축학실무",
    "AI화학공학",
    "배터리화학공학",
    "생명화학공학",
    "지속가능ESG",
    "고등해석모델링",
    "데이터분석",
    "현대대수암호",
    "플라즈마&디스플레이",
    "바이오헬스케어",
    "기능성소재화학",
    "스포츠헬스케어",
    "문학기반K-콘텐츠",
    "영어교육",
    "번역",
    "소비자광고심리",
    "미디어콘텐츠",
    "문화콘텐츠",
    "ESG지속가능행정",
    "노사상생혁신",
    "로스쿨기초법학",
    "동북아국제관계",
    "동북아지역전문가",
    "HR전문가 및 전략컨설턴트",
    "마케팅",
    "글로벌파이낸스",
    "금융/회계데이터분석",
    "글로벌마케팅",
    "응용경제경영분석",
    "지능형로봇",
    "국제협력과공생전략",
    "글로벌경제와자원관리",
    "글로벌콘텐츠코디네이터",
    "에너지·환경지속가능성",
    "ESG와미디어경영",
    "디지털문화콘텐츠",
    "수리AI디지털응용",
    "AI·데이터기반디지털비즈니스",
    "DX휴먼솔루션",
)

# 학부 안의 세부전공. 전공 이름으로 찾아도 학부가 나오게 한다
TRACKS: dict[str, tuple[str, ...]] = {
    "반도체시스템공학부": ("반도체시스템공학전공",),
    "컴퓨터정보공학부": ("지능컴퓨팅시스템전공", "지능정보전공"),
    "소프트웨어학부": ("소프트웨어전공", "인공지능전공"),
    "정보융합학부": ("비주얼테크놀로지전공", "데이터사이언스전공"),
    "로봇학부": ("AI로봇전공", "정보제어·지능시스템전공"),
    "미디어커뮤니케이션학부": (
        "미디어엔터테인먼트전공",
        "인터랙티브미디어커뮤니케이션전공",
        "전략커뮤니케이션전공",
    ),
    "동북아문화산업학부": ("문화교류전공", "문화콘텐츠개발전공"),
    "법학부": ("일반법학전공", "기업법무전공", "과학기술법무전공", "국제법무전공"),
    "국제학부": ("국제지역전공",),
    "경영학부": ("경영학전공", "빅데이터경영전공"),
    "국제통상학부": ("국제금융전공", "글로벌비즈니스전공"),
}

# 전공을 맡은 사업단. 그 게시판의 글은 전공 이름을 적지 않는다. 원문에서 확인한 짝만 둔다:
# 반도체 양성 학생은 두 연계전공 가운데 하나를 신청해야 하고(dept-semi-548),
# 로봇 양성과정은 두 연계전공 학생을 받는다(53814)
_RUN_BY = {
    "시스템반도체 연계전공": "반도체특성화대학사업단",
    "인공지능반도체 연계전공": "반도체특성화대학사업단",
    "모바일로봇 연계전공": "로봇특성화대학사업단",
    "휴머노이드 연계전공": "로봇특성화대학사업단",
}

_KIND = re.compile(r"\s*(연계|마이크로)전공$")


def second_majors() -> list[dict[str, object]]:
    """다전공 고르기 창의 묶음들. 저장하는 값에는 종류를 붙여 이름이 같은 것을 가른다."""
    return [
        {
            "label": "복수·부전공",
            "groups": {**COLLEGES_AND_DEPARTMENTS, "다전공으로만 가는 학과": list(ONLY_AS_SECOND)},
        },
        {"label": "연계전공", "groups": {"연계전공": [f"{n} 연계전공" for n in LINKED]}},
        {"label": "마이크로전공", "groups": {"마이크로전공": [f"{n} 마이크로전공" for n in MICRO]}},
    ]


def names_major(title: str, major: str) -> bool:
    """게시판이 없는 다전공을 알리는 글인가. 학과는 게시판으로 알아본다.

    `빅데이터`, `스타트업`은 아무 글에나 나온다. `빅데이터 연계전공`처럼 전공이라고 적은 글만 센다.
    """
    if not major or major in COLLEGE_OF_DEPARTMENT:
        return False
    said = _squash(title)
    name = _squash(_KIND.sub("", major).removesuffix("학과"))
    if any(name == _squash(d.removesuffix("학과")) for d in ONLY_AS_SECOND):
        return name in said
    kind = _KIND.search(major)
    # `인공지능반도체·시스템반도체 연계전공`처럼 이어 적으면 앞의 이름에는 전공이 붙지 않는다
    return bool(
        re.search(
            _loose(name)
            + rf"(?:[,/&및와과]?(?:{_ANY_NAME}))*(?:{kind.group(1) if kind else ''})?전공",
            said,
        )
    )


def runs_major(department: str, major: str) -> bool:
    """이 게시판이 그 다전공을 맡은 사업단의 것인가."""
    return bool(major) and _RUN_BY.get(major) == department


def _loose(name: str) -> str:
    """학교는 `사회복지학 연계전공`을 `사회복지연계전공`이라고도 적는다."""
    return re.escape(name.removesuffix("학")) + "학?"


def _squash(text: str) -> str:
    return re.sub(r"[\s·]", "", text).lower()


_ANY_NAME = "|".join(
    _loose(n) for n in sorted({_squash(n) for n in (*LINKED, *MICRO)}, key=len, reverse=True)
)
