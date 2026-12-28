"""광운대 단과대와 학과 이름."""

from __future__ import annotations

import re

COLLEGES_AND_DEPARTMENTS: dict[str, list[str]] = {
    "인공지능융합대학": ["컴퓨터정보공학부", "소프트웨어학부", "정보융합학부", "로봇학부"],
    "전자정보공과대학": [
        "전자공학과",
        "전자통신공학과",
        "전자융합공학과",
        "전기공학과",
        "전자재료공학과",
        "반도체시스템공학부",
    ],
    "공과대학": ["건축학과", "건축공학과", "화학공학과", "환경공학과"],
    "자연과학대학": [
        "수학과",
        "전자바이오물리학과",
        "화학과",
        "스포츠융합과학과",
        "정보콘텐츠학과",
    ],
    "인문사회과학대학": [
        "국어국문학과",
        "영어산업학과",
        "미디어커뮤니케이션학부",
        "산업심리학과",
        "동북아문화산업학부",
    ],
    "정책법학대학": ["행정학과", "법학부", "국제학부", "자산관리학과"],
    "경영대학": ["경영학부", "국제통상학부"],
    "참빛인재대학": [
        "금융부동산법무학과",
        "게임콘텐츠학과",
        "스포츠상담재활학과",
        "스마트전기전자학과",
    ],
    "인제니움학부대학": ["자율전공학부"],
}

# 교양을 맡아 모든 학부생에게 알리는 단과대학. 제 학과의 글은 제목에 학과 이름을 단다
FOR_ALL_UNDERGRADUATES = frozenset({"인제니움학부대학"})

COLLEGE_OF_DEPARTMENT: dict[str, str] = {
    dept: college for college, depts in COLLEGES_AND_DEPARTMENTS.items() for dept in depts
}

_NAMES = re.compile(
    r"(?<![가-힣])(?:"
    + "|".join(sorted(COLLEGE_OF_DEPARTMENT, key=len, reverse=True))
    + r")(?!목|\s*과학)"
)
_OPEN_TO_OTHERS = re.compile(
    r"타\s*(?:학과|학부|전공)[^,/]{0,12}(?<!불)가능"
    r"|(?:학과|학부|전공|계열)\s*(?:무관|제한\s*없)"
    r"|(?:모든|전체|(?<![가-힣])전)\s*(?:학과|학부|전공)"
    r"|(?:학과|학부|전공)[^,/]{0,6}(?:우대|우선|제외)"
    r"|(?:학과|학부|전공)\s*등\s*[^,/]{0,8}(?:계열|이공계|관련)"
)


def departments_named(text: str) -> tuple[str, ...]:
    """자격에 적힌 우리 학교 학과. 다른 학과도 된다고 적었으면 비운다.

    `참여학과`, `전공 12학점`처럼 학과 이름이 아닌 말은 세지 않는다.
    """
    if _OPEN_TO_OTHERS.search(text):
        return ()
    return tuple(dict.fromkeys(_NAMES.findall(text)))
