"""규정으로 답할 수 있는 질문. 지금은 재수강만 있다.

기준(몇 점 이하, 몇 회, 몇 과목)은 코드에 적지 않는다. `rule_reader.py`가 날마다 읽어 온
규정 원문에서 뽑고, 원문에서 찾지 못하면 답하지 않는다. 원문끼리 다르면 결론 없이
저마다 적힌 것을 보인다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

GRADES = ("A+", "A0", "B+", "B0", "C+", "C0", "D+", "D0", "F")  # 높은 성적부터

# 읽어 온 글의 이름
LAW, LAW_RESULT, ENROLL, GUIDE, OFFICE = "law", "law_result", "enroll", "guide", "office"


@dataclass(frozen=True, slots=True)
class RuleText:
    """원문에서 잘라 온 한 조각."""

    key: str
    title: str  # 학칙 제46조의4
    url: str
    text: str
    checked_on: str


@dataclass(frozen=True, slots=True)
class RuleFact:
    label: str
    value: str
    conflict: bool = False


@dataclass(frozen=True, slots=True)
class RuleAnswer:
    id: str
    topic: str
    verdict: str  # yes | no | info | conflict
    conclusion: str
    facts: tuple[RuleFact, ...]
    sources: tuple[RuleText, ...]
    office: RuleText

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "topic": self.topic,
            "purpose": "academic",  # 이 분류나 전체를 볼 때만 화면에 낸다
            "verdict": self.verdict,
            "conclusion": self.conclusion,
            "facts": [
                {"label": f.label, "value": f.value, "conflict": f.conflict} for f in self.facts
            ],
            "sources": [{"title": s.title, "url": s.url} for s in self.sources],
            "checked_on": min(s.checked_on for s in self.sources),
            "office": {"name": self.office.title, "phone": self.office.text},
        }


# ── 원문에서 자르기 ─────────────────────────────────────────────────────

# `제47조(성적)에 따라`처럼 본문에서 다른 조를 부르는 말은 조의 시작이 아니다
_ARTICLE = re.compile(
    r"제 ?(\d+) ?조(?:의? ?(\d+))? ?(?=<|\(([^()]*(?:\([^()]*\)[^()]*)*)\)(?![가-힣]))"
)
_APPENDIX = re.compile(r"부 ?칙 ?(?=[<(\[제①]|\d{4})")  # 부칙에는 고치기 전 문구가 남아 있다
_GUIDE_CHARS = 2500
_KNOWN_ARTICLES = ("회에 한하여 재수강", "재수강으로 취득한 성적")


def find_article(page: str, *needles: str) -> tuple[str, str] | None:
    """재수강을 정한 조 가운데 말이 모두 든 것을 `(제46조의4, 본문)`으로 준다."""
    text = _APPENDIX.split(re.sub(r"\s+", " ", page))[0]
    heads = list(_ARTICLE.finditer(text))
    found: tuple[str, str] | None = None
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[head.start() : end].strip()
        if not re.search(r"재수강|중복수강", head[3] or ""):
            continue
        if not any(n in body for n in _KNOWN_ARTICLES):
            return None  # 재수강을 정한 조가 새로 생겼다. 무슨 뜻인지 모르고 옛 조로 답하지 않는다
        if found is None and all(n in body for n in needles):
            found = f"제{head[1]}조" + (f"의{head[2]}" if head[2] else ""), body
    return found


def find_guide(page: str) -> str:
    """교육지원팀 성적평가 안내에서 재수강 제도 부분만. 끝을 알 수 없으면 가져오지 않는다."""
    text = re.sub(r"\s+", " ", page)
    match = re.search(rf"재수강제도 신설 및 실시.{{0,{_GUIDE_CHARS}}}?(?=성적 ?열람 ?안내)", text)
    return match[0].strip() if match else ""


def find_office(page: str) -> tuple[str, str] | None:
    """재수강을 맡은 자리의 `(부서, 대표번호)`. 담당자 이름과 메일은 가져오지 않는다."""
    text = re.sub(r"\s+", " ", page)
    match = re.search(r"재수강 관리.{0,120}?([가-힣]+팀) (02-940-\d{4})", text)
    return (match[1], match[2]) if match else None


# ── 원문에서 기준 뽑기 ───────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Criteria:
    top: str  # 이 성적 이하
    times: str
    courses: str
    without_f: bool = False  # F와 NP는 과목 수에서 뺀다고 적혀 있다


# 조항 전체가 아는 문장일 때만 기준을 읽는다. 단서 하나, 적용 학기 하나라도 새로 붙으면
# 무슨 뜻인지 알 수 없으므로 답하지 않는다. 글자만 찾으면 "다만 F는 제외한다"를 놓친다
_CLAUSE = re.compile(
    r"(?:이미수강이수하여학점을취득한과목은수강신청할수없다\.단,)?"
    r"([ABCD][+0])이하성적을취득한과목중동일과목(?:또는학과에서동일과목)?으로인정하는교과목을"
    r"(\d)회에한하여재수강할수있다\.단재학중최대(\d+)과목까지가능하다\."
)
_GUIDE_ITEMS = re.compile(r"재수강제도 ?신설 ?및 ?실시(.*?)(?=재수강 ?불가 ?과목의|$)")
_GUIDE_GRADE = re.compile(
    r"재수강조건:([ABCD][+0])이하교과목중동일과목(?:\(으로인정하는\)|으로인정하는)?교과목을"
    r"(\d)회에한하여재수강가능\.?"
)
_GUIDE_COUNT = re.compile(
    r"재수강제한범위:재학중최대(\d+)과목(\(단,?F또는NP학점은과목수에서제외\))?\.?"
)
_GUIDE_CAP = re.compile(
    r"취득성적제한:재수강후취득성적제한없음\((\d{4})학년도([12])학기부터적용\)\.?"
)


_AMENDED = re.compile(r"<(?:본조)?(?:신설|개정)[\d.,]*>")
_LATEST = (
    "①재수강으로취득한성적이재수강이전성적보다낮더라도"
    "가장최근에이수한성적및학점만을취득한것으로인정한다."
)


def _in_force(rule: RuleText) -> str:
    """띄어쓰기와 `<개정 2016. 11. 23>`을 뺀 본문. 아직 오지 않은 개정 표시는 남긴다."""

    def drop(tag: re.Match[str]) -> str:
        days = re.findall(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", tag[0])
        past = all(f"{y}-{int(m):02}-{int(d):02}" <= rule.checked_on for y, m, d in days)
        return "" if past else tag[0]

    return _AMENDED.sub(drop, re.sub(r"\s+", "", _ARTICLE.sub("", rule.text, count=1)))


def _article_criteria(rule: RuleText) -> Criteria | None:
    body = _in_force(rule)
    match = _CLAUSE.fullmatch(re.sub(r"^\((?:[^()]|\([^()]*\))*\)", "", body))
    return Criteria(match[1], match[2], match[3]) if match else None


def _guide_items(text: str) -> list[str]:
    part = _GUIDE_ITEMS.search(text)
    return [re.sub(r"\s+", "", x) for x in re.split(r"\d\) ", part[1])] if part else []


def _guide_criteria(text: str) -> Criteria | None:
    items = _guide_items(text)
    grade = [m for i in items if (m := _GUIDE_GRADE.fullmatch(i))]
    count = [m for i in items if (m := _GUIDE_COUNT.fullmatch(i))]
    known = (_GUIDE_GRADE, _GUIDE_COUNT, _GUIDE_CAP)
    new = [i for i in items if not any(p.fullmatch(i) for p in known)]
    if len(grade) != 1 or len(count) != 1 or any(re.search(r"불가|제외|다만", i) for i in new):
        return None
    return Criteria(grade[0][1], grade[0][2], count[0][1], bool(count[0][2]))


def _agreed(values: dict[str, str]) -> str:
    return next(iter(values.values())) if len(set(values.values())) == 1 else ""


@dataclass(frozen=True, slots=True)
class Question:
    kind: str  # grade | general | limit | cap | f_count
    grade: str = ""


_KOREAN_GRADE = {"에이": "a", "비": "b", "씨": "c", "시": "c", "디": "d", "에프": "f", "엔피": "np"}
_LETTER = re.compile(
    r"(?<![a-z0-9가-힣])(np|f|[abcd]\s*(?:\+|0|o|제로|플러스|쁠|플)?)(?![a-z0-9+])"
)
_SPOKEN = re.compile(r"(에이|비|씨|시|디)\s*(플러스|쁠|플|제로)|(에프|엔피)")
_HOW_MANY = re.compile(
    r"몇\s*(?:번|과목|개|회)(?:\s*까지)?|횟수|(?:과목|개)\s*수|최대|한도|제한"
    r"|(?:[2-9]|두|세)\s*(?:번|회)|8\s*과목"
)
_CAP = re.compile(
    r"(?:성적|점수)\s*(?:상한|제한|최대|캡|몇\s*까지)|상한|캡|(?:최고|최대)\s*(?:성적|점수)|최고\s*학점"
)
# 이 말들만 섞여 있으면 재수강 조건을 묻는 것이다.
# 신청 기간이나 계절학기처럼 다른 말이 있으면 답하지 않는다
_FILLER = re.compile(
    r"할\s*수|수\s*(?=있|없)|(?:있|없)(?:나요|어요|음|어|나|는지)?|가능(?:한가요|한지|해요|할까요|함|해)?|불가능?"
    r"|(?:되|돼|될|됨|됩)(?:나요|니까|는지|요|나|까요|까|냐|는|지)?|안(?=\s*(?:되|돼|될|됨|됩))|못\s*(?=하)|하(?:나요|는|고|면|려면|기)?"
    r"|한\s*과목|과목|수업|전공|교양|전필|전선|교필|교선|필수|선택|조건|기준|자격|범위|규정|성적|학점|점수"
    r"|들어(?:가|감)|포함|제외|에|받(?:은|았는데|으면|음|나요)|나(?:온|왔는데)|거|것|까지|이하|이상|부터|이면|인데|면|도|은|는|이|가|을|를|의"
)


def _grades(text: str) -> tuple[list[str], str]:
    """`(찾은 성적, 성적을 뺀 나머지)`. `비제로`도 `b0`으로 읽는다."""
    spoken = _SPOKEN.sub(
        lambda m: (
            f" {_KOREAN_GRADE[m[3]]} "
            if m[3]
            else f" {_KOREAN_GRADE[m[1]]}{'0' if m[2] == '제로' else '+'} "
        ),
        text,
    )
    found: list[str] = []
    for match in _LETTER.finditer(spoken):
        raw = re.sub(r"\s+", "", match[1])
        if raw not in {"f", "np"} and len(raw) > 1:
            raw = raw[0] + ("0" if raw[1:] in {"0", "o", "제로"} else "+")
        if raw.upper() not in found:
            found.append(raw.upper())
    return found, _LETTER.sub(" ", spoken)


_ASKS_IF = re.compile(
    r"\s*(?:[은이을도]\s)?\s*(?:(?:안|못)\s*)?"
    r"(?:(?:되|돼|될|된|가능|불가|할\s*수|해도|하나|하려|할래)[^성점면]*)?[\s?!.]*"
)


def _asks_if_allowed(text: str) -> bool:
    """`B0 재수강 되나요`처럼 받은 성적을 앞에, 되는지를 뒤에 적은 말인가.

    `A+ 재수강 성적`, `A+ 되나요 재수강하면`은 재수강해서 받을 성적을 묻는다.
    """
    before, after = text.split("재수강", 1)
    asked_first = re.search(r"되나|되요|돼|될|가능|있|까지|받(?:나|을|아|음)", before)
    return bool(_grades(before)[0]) and not asked_first and bool(_ASKS_IF.fullmatch(after))


def read_question(query: str) -> Question | None:
    """재수강 조건을 묻는 말이면 무엇을 묻는지, 아니면 None."""
    text = re.sub(r"재\s*수강", " 재수강 ", query.strip().lower())
    if "재수강" not in text:
        return None
    grades, rest = _grades(text)
    if grades and re.search(r"필수|제외|포함", rest) and not _HOW_MANY.search(rest):
        return None  # `F 받으면 재수강 필수?`는 되는지가 아니라 해야 하는지를 묻는다
    ranged = bool(re.search(r"이하|이상|미만|초과", rest))
    capped = bool(_CAP.search(rest))
    if capped and re.search(r"횟수|번|과목|개|회", rest) and not re.search(r"성적|점수", rest):
        # `재수강 횟수 상한`은 받을 성적이 아니라 몇 번까지인지를 묻는다
        capped, rest = False, re.sub(r"상한|캡", " 한도 ", rest)
    rest = _CAP.sub(" ", rest)
    counted = bool(_HOW_MANY.search(rest))
    left = _FILLER.sub(" ", _HOW_MANY.sub(" ", rest.replace("재수강", " ")))
    if re.search(r"[0-9a-z가-힣]", left):
        return None

    if not grades:
        return Question("cap" if capped else "limit" if counted else "general")
    if counted:
        if capped or not set(grades) <= {"F", "NP"}:
            return None
        if re.search(r"과목|개", rest):
            return Question("f_count")
        return Question("limit") if grades == ["F"] else None
    if grades == ["NP"] or capped:
        return None  # NP를 재수강할 수 있는지는 어느 자료에도 바로 적혀 있지 않다
    if len(grades) > 1 or ranged or (grades != ["F"] and not _asks_if_allowed(text)):
        return Question("general")
    return Question("grade", grades[0])


def answer(query: str, texts: Mapping[str, RuleText]) -> RuleAnswer | None:
    """규정으로 답할 수 있으면 답을, 아니면 None을 준다."""
    question = read_question(query)
    law, office = texts.get(LAW), texts.get(OFFICE)
    if question is None or law is None or office is None:
        return None
    guide = texts.get(GUIDE)
    limits = [t for t in (law, texts.get(ENROLL), guide) if t]
    if len(limits) < 3:  # 찾지 못한 자료에 다른 말이 있을 수 있다
        return None
    read = {
        t.title: _guide_criteria(t.text) if t is guide else _article_criteria(t) for t in limits
    }
    known = {name: c for name, c in read.items() if c is not None}
    if len(known) < len(limits):  # 하나라도 읽지 못하면 나머지로 단정하지 않는다
        return None
    tops = {name: c.top for name, c in known.items()}
    top = _agreed(tops)
    if tops and not top:  # 몇 점부터인지가 자료마다 다르면 아무 결론도 내지 않는다
        facts = tuple(RuleFact(name, f"{v} 이하", conflict=True) for name, v in tops.items())
        return RuleAnswer("retake", "재수강", "conflict", "기준 성적", facts, tuple(limits), office)
    if top not in GRADES:
        return None

    times_by = {name: c.times for name, c in known.items()}
    courses_by = {name: c.courses for name, c in known.items()}
    times = _limit_fact("같은 과목", times_by, "회까지")
    courses = _limit_fact("재학 중", courses_by, "과목까지")
    law_courses = known[law.title].courses
    # 안내에는 빼 준다고 있는데 학칙에는 그런 말이 없다
    unclear = guide is not None and known[guide.title].without_f
    unclear_fact = (
        (RuleFact(f"F·NP도 {law_courses}과목에 들어가는지", "자료가 서로 다름", conflict=True),)
        if unclear
        else ()
    )
    only = f"{top} 이하만 재수강할 수 있어요"
    basis = tuple(t for t in limits if t is not guide)

    if question.kind == "f_count":
        if not unclear or guide is None:
            return None
        facts = (
            RuleFact(law.title, f"재학 중 {law_courses}과목까지", conflict=True),
            RuleFact(guide.title, f"F·NP는 {law_courses}과목에서 제외", conflict=True),
        )
        return RuleAnswer(
            "retake-f-count",
            "F·NP 재수강",
            "conflict",
            f"재학 중 {law_courses}과목에 들어가는지",
            facts,
            (law, guide),
            office,
        )

    if question.kind == "grade":
        allowed = _allows(top, question.grade)
        if allowed is not None:
            facts = ()
            if allowed:
                facts = times + (unclear_fact or courses if question.grade == "F" else courses)
            sources = (*basis, guide) if guide and question.grade == "F" else basis
            verdict = "yes" if allowed else "no"
            topic = f"{question.grade} 재수강"
            return RuleAnswer("retake-grade", topic, verdict, only, facts, sources, office)

    cap = _no_cap(guide)
    result = texts.get(LAW_RESULT)
    latest = result is not None and _LATEST in _in_force(result)
    if question.kind == "cap":
        if not cap or guide is None:
            return None
        facts = (RuleFact("적용", f"{cap}부터"),)
        if latest:
            facts += (RuleFact("반영", "가장 최근 성적"),)
        sources = (guide, result) if latest and result else (guide,)
        return RuleAnswer(
            "retake-cap",
            "재수강 성적",
            "info",
            "받을 수 있는 성적에 상한이 없어요",
            facts,
            sources,
            office,
        )
    if question.kind == "limit":
        rows = times + courses
        if not rows:
            return None
        for label, by, unit in (
            ("같은 과목 몇 회까지인지", times_by, "회까지"),
            ("재학 중 몇 과목까지인지", courses_by, "과목까지"),
        ):
            if by and not _agreed(by):  # 저마다 적힌 것을 나란히 보인다
                facts = tuple(RuleFact(name, f"{v}{unit}", conflict=True) for name, v in by.items())
                return RuleAnswer(
                    "retake-limit", "재수강 횟수", "conflict", label, facts, tuple(limits), office
                )
        conclusion = ", ".join(f"{f.label} {f.value}" for f in rows)
        facts = unclear_fact
        return RuleAnswer(
            "retake-limit", "재수강 횟수", "info", conclusion, facts, tuple(limits), office
        )

    grade_notes = (["상한 없음"] if cap else []) + (["가장 최근 성적 반영"] if latest else [])
    facts = times + courses
    if grade_notes:
        facts += (RuleFact("성적", ", ".join(grade_notes)),)
    sources = basis + ((result,) if latest and result else ()) + ((guide,) if cap and guide else ())
    return RuleAnswer("retake", "재수강", "info", only, facts, sources, office)


def _no_cap(guide: RuleText | None) -> str:
    """받을 성적에 상한이 없어진 학기. 아직 오지 않았거나 다른 단서가 있으면 빈 글자."""
    found = [m for i in _guide_items(guide.text) if (m := _GUIDE_CAP.fullmatch(i))] if guide else []
    if guide is None or len(found) != 1:
        return ""
    year, term = found[0][1], found[0][2]
    starts = f"{year}-{'03' if term == '1' else '09'}-01"
    return f"{year}학년도 {term}학기" if starts <= guide.checked_on else ""


def _limit_fact(label: str, values: dict[str, str], unit: str) -> tuple[RuleFact, ...]:
    if not values:
        return ()
    value = _agreed(values)
    if not value:
        return (RuleFact(label, "자료가 서로 다름", conflict=True),)
    return (RuleFact(label, f"{value}{unit}"),)


def _allows(top: str, grade: str) -> bool | None:
    """`B`처럼 `+`와 `0`을 가리지 않은 성적은 둘의 답이 같을 때만 정한다."""
    same = [g for g in GRADES if g == grade or (len(grade) == 1 and g[0] == grade)]
    verdicts = {GRADES.index(g) >= GRADES.index(top) for g in same}
    return verdicts.pop() if len(verdicts) == 1 else None
