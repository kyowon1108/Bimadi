"""자주 묻는 질문과 답. KW Campus가 학교 규정과 안내에서 정리한 자료를 읽고 찾는다.

답은 여기에 적지 않는다. `app/adapters/question_source.py`가 날마다 새 판을 받아 온다.
찾는 방법(두 글자씩 겹쳐 보기, 줄임말, 확실한 답 가리기)은 KW Campus의 knowledge.py에서 옮겼다.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Set
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from app.domain.emphasis import mark, sentences
from app.domain.originals import readable_url
from app.domain.plain_words import undot
from app.domain.school_rules import _grades, read_question
from app.domain.search import is_excluded_query_word, question_synonyms
from app.domain.search.hangul import jamo
from app.domain.search.lexicon import ASPECTS, PLAIN_VERBS, SHORT, VERBS

# 자료의 분류 22개를 학생이 찾는 묶음으로 모은다. 모르는 분류는 마지막 묶음에 넣는다
GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("money", "장학금, 등록금", ("장학", "등록·등록금")),
    ("course", "수강, 성적", ("수강신청", "재수강·성적", "수업·출석", "계절학기")),
    ("leave", "휴학, 복학", ("학적변동", "병무·예비군")),
    ("degree", "전공, 졸업", ("졸업", "다전공", "전과·전공배정")),
    ("career", "교류, 취업", ("학점교류·교환학생", "진로·취업")),
    ("campus", "학교생활", ("기숙사", "학식·편의시설", "셔틀·교통", "도서관", "동아리·학생자치")),
    ("office", "증명서, 상담", ("증명서·학생증", "IT·계정", "상담·학생지원", "기타")),
)
_GROUP_OF = {c: key for key, _, names in GROUPS for c in names}

# 학생이 줄여 부르는 말. 자료에 쓰인 말로 바꾼다
SYNONYMS = question_synonyms()
# 낱말 첫머리에 있을 때만 줄임말로 본다. `공인`은 `전공인정`, `영장`은 `수영장` 안에도 있다
_WORD_START = frozenset(
    {"공인", "전선", "교선", "전정", "정융", "소융", "인융", "국근", "교근", "컴정", "영장"}
)
_WEIGHTS = {"questions": 3.0, "category": 2.0, "answer": 1.0, "conditions": 0.5, "how_to": 0.5}
_SYNONYM_WEIGHT = 0.5
_PHRASE_WEIGHT = 1.0  # 질문 하나와 통째로 닮은 정도
FLOOR = 0.2  # 이보다 덜 겹치면 결과에 넣지 않는다
_LIGHT = 0.5  # `다녀왔는데` 같은 풀이말과 한 글자 낱말. 무엇에 대한 것인지를 덜 알려 준다
_IN_ANSWER = 0.5  # 찾는 말이 질문이 아니라 답에만 있다
_FAR = 0.3  # 맨 위의 이만큼도 안 되면 다른 이야기로 본다
_FIT_SHARE = 0.65  # 가장 잘 맞는 질문에 견줘 이만큼은 겹쳐야 남긴다
_NEAR = 10  # 문장 하나에 보이는 질문
_NEIGHBOURS = 30  # 비슷한 질문을 고를 때 이만큼 견준다
_UNSURE = 0.5  # 물어본 말의 절반도 맞는 질문이 없으면 확실하지 않다고 본다
_FEW = 5  # 맨 위가 틀렸으면 맞는 답은 대개 이 안에 있다
_SURELY = 3  # 확실하지 않을 때 보이는 질문. 맨 위와 비슷하게 맞는 것이 더 있으면 `_FEW`까지
STRONG = 0.7  # 이만큼 겹치고 중요한 낱말이 모두 있어야 확실한 답으로 본다
_KEY_WORD = 0.25
_TOPIC_BOOST = 1.3
_MAX_SHORT = 6  # 줄임말을 길게 이어 붙인 검색어가 서버를 붙잡지 않게 한다
_REPEATED = 0.8
# 무엇을 묻는지가 아니라 어떻게 묻는지를 나타내는 말. 이것만 겹친 질문은 결과에 넣지 않는다
_ASKING = re.compile(
    r"(?:언제|어디|어떻게|어케|어떡|얼마|무엇|무슨|뭐|뭘|누가|누구|왜|가능|되|돼|됐|됩|됨|있|없(?!어[지져졌질])|싶|했|합니"
    r"|하나|하는|하려|하고|하면|하지|해야|해요|해도|받[은을으아나]|알려|궁금|여쭤|괜찮|혹시|그냥|거의|갑자기|안녕"
    r"|이번|다음|지난|저번|요번|지금|아직)[가-힣]*"
    r"|같(?:[은아다애]|습니)[가-힣]*"
    r"|몇(?:번|시|개|명|점|일|시간|퍼센트)?(?:까지|부터|이나|인가|이|에|을)?[요야]?"
    r"|(?:수|때|거|것)[은는이가을를도에]?|제가|저는|저도|내가|나는|이미|이제"
    r"|함|할|할지|될|될지|된|해|하|걸|건|게|좀|더|꼭|또|다|안|못|내|제|저|나"
)
# 언제의 일인지를 나타내는 말. 답은 학기마다 따로 있지 않다
_THIS_TERM = re.compile(
    r"(?:이번|다음|지난|저번|요번)\s*학기[가-힣]*"
    r"|(?:\d{4}\s?(?:학년도|년도?)|(?<!\d)2\d\s?(?:학년도|년도?(?![가-힣])))(?:\s*[1-4]학기)?[가-힣]*"
    r"|(?<![\d/.])(?:20)?2\d[ -][12](?:학기[가-힣]*|(?![\d가-힣/.]))"
    r"|(?<![\d/.])20[23]\d(?![\d/.가-힣])"
)
# 붙여 쓴 `수강포기언제까지`를 나누고, `신청할 수 있나요`에서 `신청할`만 남긴다
_JOINED = re.compile(r"(?<=[가-힣]{2})(?=언제|어디|어떻게|얼마|무엇|몇)")


def _ending_in(first: str, vowels: Iterable[int] = range(21)) -> str:
    """받침이 `first`와 같은 글자들. `vowels`는 가운뎃소리의 차례다."""
    tail = (ord(first) - 0xAC00) % 28
    return "".join(chr(0xAC00 + a * 588 + v * 28 + tail) for a in range(19) for v in vowels)


_ABLE = re.compile(rf"(?<=[{_ending_in('갈')}])(?<!필)\s*수\s*[있없][가-힣]*")
# 이름말에 붙는 `하다`, `되다`, `이다`. 떼고 남은 것이 찾는 말이다(`휴학하는데` → `휴학`)
_NOUN_END = re.compile(
    r"(?:하(?:[는면고려나지기게여도러자네냐니던][가-힣]*)?|해(?:[요서야도줘주봐보][가-힣]*)?|했[가-힣]*"
    r"|할(?:까[가-힣]*|지|때)?|한(?:[다데지가][가-힣]*)?|합니[가-힣]*|(?<!사물)(?<!우편)(?<!보관)함"
    r"|되[가-힣]*|돼[가-힣]*|됐[가-힣]*|됩니[가-힣]*|된(?:[다데지가][가-힣]*)?|될(?:까[가-힣]*|지)?|됨"
    r"|인(?:데|가|지)[가-힣]*|입니[가-힣]*|이?[에예]요|이야)$"
)
# 풀이말의 어미(`놓쳤는데`, `나가면`, `나눠서`, `나와요`)
_VERB_END = re.compile(
    rf"(?:(?<=[{_ending_in('갔')}])[가-힣]+|[는은던]데[가-힣]*|(?:으|려)?면|려고"
    rf"|(?<=[{_ending_in('가', (0, 1, 4, 6, 9, 14))}])[서야요]"
    r"|[나까가어아]요|지만|습니[가-힣]*|니까)$"
)
# 학과를 줄인 말. 어느 학과인지보다 무엇을 하려는지가 먼저다
_DEPARTMENT = re.compile(
    "|".join(
        k
        for k, v in {**{k: " ".join(v) for k, v in SHORT.items()}, **SYNONYMS}.items()
        if re.fullmatch(r"(?:[가-힣]+(?:학과|학부|대학) ?)+", v)
    )
)
_MOVE = re.compile(rf"((?:{_DEPARTMENT.pattern})[가-힣]*로)\s+(?:가|갈|넘어)[가-힣]*")
_NAMED = re.compile(r"([가-힣]+)(?:학과|학부)")  # 제목에 적힌 학과 이름
_FROM_TO = re.compile(r"[가-힣]+(?:에서|으?로)\s+(?=.*옮)")  # 옮긴다는 말 앞의 `어디에서 어디로`


def _any_form(verb: str) -> re.Pattern[str]:
    """낱자로 푼 어간. `미루`는 `미뤘`, `들어오`는 `들어와`와도 맞고 `나눔장학금`은 다르다."""
    stem = re.sub(
        r"(?<=ㅇ)ㅗ$",
        "[ㅗㅘ]",
        re.sub("ㅣ$", "[ㅣㅕ]", re.sub("ㅎㅏ$", "ㅎ[ㅏㅐ]", jamo(verb))),
    )
    return re.compile(rf"{stem}(?!ㅁ[ㄱ-ㅎ])")


_VERBS = [(verb, _any_form(verb)) for verb in VERBS]
_PARTICLE = re.compile(
    r"(?:에서|에는|에도|에게|까지|부터|보다|처럼|마다|으로|이랑|이나|[은는이가을를에의도만로와과랑요야])$"
)
# 숫자는 단위까지 한 낱말이다. `22학점`과 `22학번`은 다르고, `3.5`는 `3`과 `5`가 아니다
_NUMBER = re.compile(
    r"(?<![\d.])\d+\.\d+(?![\d.])|\d+(?:\s?(학점|학번|학기|학년|시간|과목|구간|유형)|[가-힣])?"
)
_LEAD = re.compile(r"(?:은|는|이|가)?\s*(?:다음|아래)(?:과|와) 같습니다\.$")
_ENDINGS = frozenset("야요임냐니여음함됨")
_TAIL = re.compile(
    r"(하|할|해|했|함|한|합|받|되|돼|됨|된|될|은|는|이|가|을|를|도|만|에|으|로|랑|과|와|좀|까|면|려|야|임|요|인)"
    r"[가-힣]*"
)
# 자료를 만든 쪽이 스스로에게 남긴 메모. 학생에게 보일 말이 아니다
_NOTE_TO_SELF = re.compile(
    r"(?:[^.]|\.(?=\d))*\b(?:high|medium|low)(?:으로|로) (?:둡|두었|표시)[^.]*\.?"
)
_PHONE = re.compile(r"(?<!\d)(?:0\d{1,2}-\d{3,4}|1\d{3})-\d{4}(?!\d)")
_RULE_URL = re.compile(r"rule\.kw\.ac\.kr/.*[?&]SEQ=(\d+)&SEQ_HISTORY=(\d+)")


@dataclass(frozen=True, slots=True)
class Source:
    title: str
    url: str
    effective_date: str = ""

    @property
    def rule_edition(self) -> tuple[int, int] | None:
        """규정이면 `(규정 번호, 판 번호)`. 판 번호는 개정할 때마다 커진다."""
        found = _RULE_URL.search(self.url)
        return (int(found[1]), int(found[2])) if found else None


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    category: str
    phrasings: tuple[str, ...]
    answer: str
    conditions: tuple[str, ...]
    how_to: str
    office_name: str
    office_phone: str
    sources: tuple[Source, ...]
    differs: str  # 학교 자료끼리 다른 점
    sure: bool
    checked_on: str
    valid_until: str = ""

    @property
    def title(self) -> str:
        return self.phrasings[0]

    @property
    def group(self) -> str:
        return _GROUP_OF.get(self.category, GROUPS[-1][0])

    @property
    def fingerprint(self) -> str:
        """답의 글이 바뀌었는지 알아보는 값."""
        said = "\n".join([self.answer, *self.conditions, self.how_to, self.differs])
        return hashlib.sha256(said.encode()).hexdigest()[:16]

    def past(self, today: date) -> bool:
        """답에 적힌 날짜가 지났다."""
        return bool(self.valid_until) and self.valid_until < today.isoformat()

    def revised(self, editions: dict[int, int]) -> bool:
        """답이 근거로 삼은 규정이 그 뒤에 개정됐다."""
        cited = (s.rule_edition for s in self.sources)
        return any(c is not None and editions.get(c[0], 0) > c[1] for c in cited)

    def to_row(self, today: date) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.title,
            "category": undot(self.category),
            "group": self.group,
            "past": self.past(today),
        }

    def to_dict(self, today: date, editions: dict[int, int]) -> dict[str, Any]:
        conclusion, rest = split_answer(self.answer)
        conditions = without_repeats(self.conditions, self.answer)
        phone = _PHONE.search(self.office_phone)
        shown: set[str] = set()  # 같은 값은 처음 한 번만 굵게 보인다
        return {
            **self.to_row(today),
            "conclusion": conclusion,
            "paragraphs": rest,
            "conditions": conditions,
            "how_to": self.how_to,
            "differs": self.differs,
            "rich": {
                "conclusion": mark(conclusion, shown),
                "paragraphs": [mark(x, shown) for x in rest],
                "conditions": [mark(x, shown) for x in conditions],
                "how_to": [mark(x) for x in sentences(self.how_to)],
                "differs": [mark(x) for x in sentences(self.differs)],
            },
            "sure": self.sure,
            "revised": self.revised(editions),
            "office": {
                "name": self.office_name,
                "phone": self.office_phone,
                "tel": phone[0].replace("-", "") if phone else "",
            },
            "sources": [
                {
                    "title": s.title,
                    "url": readable_url(s.url, s.effective_date, today),
                    "effective_date": s.effective_date,
                }
                for s in self.sources
            ],
            "checked_on": self.checked_on,
        }


def split_answer(text: str) -> tuple[str, list[str]]:
    """첫 문장과 나머지. 나머지는 문장마다 한 줄이다. `2026.8.12.` 같은 날짜에서는 끊지 않는다."""
    lines = [
        part.strip()
        for line in text.split("\n")
        for part in re.split(r"(?<=[가-힣]\.)\s+", line)
        if part.strip()
    ]
    if not lines:
        return "", []
    return (_LEAD.sub("", lines[0]) or lines[0]), lines[1:]


def without_repeats(conditions: Iterable[str], answer: str) -> list[str]:
    """답에 이미 있는 말은 뺀다. 숫자나 조건이 하나라도 새로 있으면 남긴다."""
    conclusion, rest = split_answer(answer)
    said = [_tight(s) for s in (conclusion, *rest)]
    numbers = set(re.findall(r"\d+", answer))
    return [
        c
        for c in conditions
        if set(re.findall(r"\d+", c)) - numbers
        or not any(len(_tight(c) & s) >= _REPEATED * len(_tight(c)) for s in said)
    ]


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def parse_questions(payload: Any) -> list[Question]:
    """받은 자료를 읽는다. 질문, 답, 근거 주소 가운데 하나라도 없는 항목은 버린다."""
    out, seen = [], set()
    for raw in payload.get("entries", []) if isinstance(payload, dict) else []:
        if not isinstance(raw, dict):
            continue
        key, answer = _text(raw.get("id")), raw.get("answer")
        asked = tuple(q for q in map(_text, raw.get("questions") or ()) if q)
        sources: dict[str, Source] = {}
        for s in raw.get("sources") or ():
            url = _text(s.get("url")) if isinstance(s, dict) else ""
            if _is_page(url):
                title = _source_title(s)
                sources.setdefault(
                    f"{title}|{url}", Source(title, url, _text(s.get("effective_date")))
                )
        if not key or key in seen or not asked or not isinstance(answer, str) or not answer.strip():
            continue
        if not sources:
            continue
        seen.add(key)
        office = raw.get("contact_office") if isinstance(raw.get("contact_office"), dict) else {}
        out.append(
            Question(
                id=key,
                category=_text(raw.get("category")),
                phrasings=asked,
                answer=answer.strip(),
                conditions=tuple(
                    c for c in map(_text, raw.get("conditions_exceptions") or ()) if c
                ),
                how_to=_text(raw.get("how_to")),
                office_name=_text(office.get("name")),
                office_phone=_text(office.get("phone")),
                sources=tuple(sources.values()),
                differs=_NOTE_TO_SELF.sub("", _text(raw.get("disagreement"))).strip(),
                sure=raw.get("confidence") != "low",
                checked_on=_text(raw.get("last_verified")),
                valid_until=_day(raw.get("valid_until")),
            )
        )
    return out


def _is_page(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return (
            parts.scheme in {"https", "http"} and bool(parts.hostname) and "@" not in parts.netloc
        )
    except ValueError:
        return False


def _day(value: Any) -> str:
    """`2026-11-02`. 날짜로 읽히지 않으면 지난 것으로 본다."""
    if value is None or value == "":
        return ""
    try:
        return date.fromisoformat(value if isinstance(value, str) else "").isoformat()
    except ValueError:
        return date.min.isoformat()


def _source_title(raw: dict[str, Any]) -> str:
    regulation, article = _text(raw.get("regulation")), _text(raw.get("article"))
    return f"{regulation} {article}".strip() if regulation else _text(raw.get("title")) or "원문"


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    # `c++`과 `c#`은 성적 `C`가 아니다
    text = re.sub(r"(?<![a-z])([a-z])(\+\+|#)", lambda m: m[1] + _SIGN[m[2]], text)
    return re.sub(r"[^0-9a-z가-힣/.]+|(?<!\d)\.|\.(?!\d)", " ", text).strip()


def topic_words(query: str) -> list[str]:
    """`휴학 언제까지`에서 `휴학`. 묻는 말을 뺀 나머지다."""
    return [w for w in _norm(query).split() if not _ASKING.fullmatch(w)]


def scholarship_names(title: str) -> list[str]:
    """제목에 나온 장학금 이름. `국장 신청 언제임?`은 `국가장학금`이다."""
    spelled = [w for k in _synonym_keys(title) for w in SYNONYMS[k].split()]
    words = [re.sub(r"(장학금)[가-힣]+$", r"\1", w) for w in topic_words(title)]
    return [w for w in dict.fromkeys([*words, *spelled]) if w.endswith("장학금")]


_SIGN = {"++": "plusplus", "#": "sharp"}
_ENGLISH = re.compile(r"([a-z]{2,})")


def _grams(text: str) -> Counter[str]:
    """낱말마다 이웃한 두 글자. `수강포기`가 `포기`와도 맞는다. 영문은 낱말 하나를 통째로 센다."""
    return _grams_in(_norm(text))


def _grams_in(text: str) -> Counter[str]:
    """`_norm`을 거친 글에서 센다."""
    out = Counter(m[0].replace(" ", "") for m in _NUMBER.finditer(text))
    for word in _NUMBER.sub(lambda m: f" {m[1] or ''}", text).replace(".", " ").split():
        # `posco`의 `sc`가 `instagram`이나 주소 속의 두 글자와 맞지 않게 한다
        for piece in _ENGLISH.split(word):
            if _ENGLISH.fullmatch(piece) or piece == word and len(word) == 1:
                out[piece] += 1
            else:
                out.update(piece[i : i + 2] for i in range(len(piece) - 1))
    return out


def _tight(text: str) -> frozenset[str]:
    return _tight_in(_norm(text))


def _tight_in(text: str) -> frozenset[str]:
    """띄어쓰기를 지운 말의 이웃한 두 글자. `몇번`과 `몇 번까지`가 맞는다."""
    word = text.replace(" ", "").replace(".", "")
    return frozenset(word[i : i + 2] for i in range(len(word) - 1))


def _overlap(a: frozenset[str], b: frozenset[str]) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def _joined(texts: Iterable[str]) -> str:
    return " ".join(filter(None, texts))


def _topic_grams(asked: Iterable[Set[str]], main: Set[str]) -> Set[str]:
    """제목과 분류에 있거나, 묻는 말 두 가지 이상에 나온 글자. 한 번만 스친 말은 뺀다."""
    often: Counter[str] = Counter(g for grams in asked for g in grams)
    return main | {g for g, n in often.items() if n >= 2}


def _synonym_keys(query: str) -> list[str]:
    words = _norm(query).split()
    tight = "".join(words)
    found = [
        k
        for k in SYNONYMS
        if (any(w.startswith(k) for w in words) if k in _WORD_START else k in tight)
    ]
    return found[:_MAX_SHORT]


def _shorthand(word: str) -> str:
    """낱말이 줄임말이거나 줄임말에 어미만 붙은 것이면 그 줄임말(`드랍하려면` → `드랍`)."""
    if word in SYNONYMS:
        return word
    keys = [k for k in _synonym_keys(word) if word.startswith(k)]
    for key in sorted(keys, key=len, reverse=True):
        if _TAIL.fullmatch(word[len(key) :]):
            return key
    return ""


def _same_grams(word: str) -> list[set[str]]:
    """낱말과 그 낱말을 달리 부르는 말들. 말마다 이웃한 두 글자로 푼다."""
    same = [word, *(w for k in _synonym_keys(word) for w in SYNONYMS[k].split())]
    return [set(_grams(w)) for w in same]


def _is_loose(word: str) -> bool:
    """대상에 따라 뜻이 달라지는 동사나 방법, 조건, 비용처럼 주제에 덧붙는 말."""
    return (word in VERBS and word not in PLAIN_VERBS) or word in ASPECTS


def _enough(grams: Collection[str]) -> float:
    """낱말이 제대로 들었다고 볼 글자 수. `국제학생증`의 `학생증`은 되고 `학생`만으로는 안 된다."""
    return max(len(grams) / 2, min(len(grams), 2))


@dataclass(frozen=True, slots=True)
class Hit:
    question: Question
    strong: bool
    asked: bool  # 찾는 말이 답이 아니라 질문 문장에 들어 있다


class QuestionIndex:
    """질문을 찾는 표. 자료가 바뀌면 새로 만든다."""

    def __init__(self, questions: Iterable[Question]) -> None:
        self.questions = tuple(questions)
        self.by_id = {q.id: q for q in self.questions}
        postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        self._phrases: list[list[frozenset[str]]] = []
        self._asked: list[Set[str]] = []
        self._titles: list[str] = []
        self._said: list[Set[str]] = []
        self._said_words: list[Set[str]] = []
        self._all_words: list[Set[str]] = []
        raw_words: set[str] = set()
        for i, q in enumerate(self.questions):
            # 다듬는 일이 가장 오래 걸린다. 질문마다 한 번만 다듬어 아래에서 나눠 쓴다
            asked = [_norm(p) for p in q.phrasings]
            category, answer, how_to = _norm(q.category), _norm(q.answer), _norm(q.how_to)
            fields = {
                "questions": _joined(asked),
                "category": category,
                "answer": answer,
                "conditions": _joined(map(_norm, q.conditions)),
                "how_to": how_to,
            }
            weights: Counter[str] = Counter()
            for name, text in fields.items():
                for gram, n in _grams_in(text).items():
                    weights[gram] += _WEIGHTS[name] * (1 + math.log(n))
            for gram, weight in weights.items():
                postings[gram].append((i, weight))
            said = _joined([*asked, category])
            self._phrases.append([_tight_in(p) for p in asked])
            self._asked.append(
                _topic_grams(
                    map(set, map(_grams_in, asked)), {*_grams_in(f"{asked[0]} {category}")}
                )
            )
            self._titles.append(asked[0])
            self._said.append({*_grams_in(said)})
            self._said_words.append({*said.split()})
            self._all_words.append({*_joined(fields.values()).split()})
            raw_words |= {*fields["questions"].split(), *answer.split()}
        self._postings = dict(postings)
        self._names = [
            {g for name in _NAMED.findall(q.title) for g in _grams(name)} for q in self.questions
        ]
        self._words = raw_words | {
            bare for w in raw_words if len(bare := _PARTICLE.sub("", w)) >= 2
        }
        total = len(self.questions) or 1
        self._idf = {g: math.log(1 + total / len(p)) for g, p in postings.items()}
        often = Counter(g for said in self._said for g in said)
        self._rare = {g: math.log(1 + total / n) for g, n in often.items()}

    def search(self, query: str, limit: int = 20) -> list[Hit]:
        """잘 맞는 것부터. 물어본 말과 거의 겹치지 않는 것은 뺀다."""
        return self._find(query, limit, browsing=False)

    def alike(self, title: str) -> list[Hit]:
        """이 질문과 비슷한 질문. 답을 찾는 것이 아니라 둘러보는 것이라 덜 자른다."""
        return self._find(title, _NEIGHBOURS, browsing=True)

    def _find(self, query: str, limit: int, *, browsing: bool) -> list[Hit]:
        if not browsing:
            rq = read_question(query)
            if rq and rq.kind == "grade":
                # `B0 재수강`처럼 성적을 콕 집어 물어도 답에는 기준 성적(몇 점 이하)만 적혀 있다
                query = "재수강 몇 점 이하"
            elif "재수강" in query:
                # `B0 재수강 횟수`처럼 성적 등급이 섞여도 학점포기 답이 먼저 나오지 않게 한다
                grades, rest = _grades(query.lower())
                if grades and rest.strip():
                    query = rest.strip()
        words = self._words_of(query)
        wanted: Counter[str] = Counter()
        for word, weight in words.items():
            for gram, n in _grams(word).items():
                wanted[gram] += weight * min(n, 2)
            for gram, n in _grams(" ".join(SYNONYMS[k] for k in _synonym_keys(word))).items():
                wanted[gram] += (
                    (1 if word in VERBS or word in ASPECTS else _SYNONYM_WEIGHT)
                    * weight
                    * min(n, 2)
                )
        fit, told, nouns = self._fits(words)
        floor = FLOOR / 2 if browsing else FLOOR
        scores: Counter[int] = Counter()
        for gram, weight in wanted.items():
            for i, w in self._postings.get(gram, ()):
                if fit[i] >= floor:
                    scores[i] += self._idf[gram] * w * weight
        plain = _tight(query)
        asked = _tight(" ".join([query, *(SYNONYMS[k] for k in _synonym_keys(query))]))
        topic = [_same_grams(w) for w in words if w not in ASPECTS] or [
            _same_grams(w) for w in words
        ]
        aspects = [[_same_grams(w)] for w in words if w in ASPECTS] if len(words) > 1 else []
        for i in scores:
            scores[i] *= 1 + _PHRASE_WEIGHT * max(
                max(_overlap(plain, p), _overlap(asked, p)) for p in self._phrases[i]
            )
            if self._is_asked(topic, i):  # 찾는 말이 답 어딘가가 아니라 질문에 적힌 것을 앞에 둔다
                scores[i] *= _TOPIC_BOOST
                for aspect in aspects:
                    if self._is_asked(aspect, i):
                        scores[i] *= _TOPIC_BOOST
            if self._names[i] and not self._names[i] & wanted.keys():
                scores[i] /= _TOPIC_BOOST  # 묻지 않은 학과의 답은 모두에게 맞는 답보다 뒤에 둔다
        typed = _norm(query)  # 있는 질문을 그대로 쳤으면 그 질문이 맨 앞이다
        ranked = sorted(scores, key=lambda i: (self._titles[i] != typed, -scores[i], i))
        if browsing:
            pass
        elif ranked and "".join(words) != "".join(_norm(query).split()):
            ranked = self._matching(ranked, scores, fit, told, nouns, topic)
        elif ranked:
            ranked = self._keyword_matching(ranked, scores, fit, told, nouns, multi=len(words) > 1)
        share, keyed = self._shares(query)
        said = [_same_grams(w) for w in _norm(query).split()]
        return [
            Hit(
                self.questions[i],
                share[i] >= STRONG and (keyed is None or i in keyed),
                self._is_asked(said, i),
            )
            for i in ranked[:limit]
        ]

    @staticmethod
    def _keyword_matching(
        ranked: list[int],
        scores: Counter[int],
        fit: Counter[int],
        told: Counter[int],
        nouns: tuple[Counter[int], int],
        *,
        multi: bool,
    ) -> list[int]:
        """낱말 검색에서도 주제 명사가 빠진 질문과 답에만 스친 질문을 자른다."""
        noun_hits, noun_total = nouns
        if multi and noun_total >= 2:
            max_nouns = max((noun_hits[i] for i in ranked), default=0)
            if max_nouns < noun_total and max(told[i] for i in ranked) < _UNSURE:
                return []
            if max_nouns >= 2:
                ranked = [i for i in ranked if noun_hits[i] == max_nouns]
        elif multi and noun_total == 1:
            if max((noun_hits[i] for i in ranked), default=0) == 0:
                return []
            ranked = [i for i in ranked if noun_hits[i] >= 1]
        elif multi and max(told[i] for i in ranked) < _UNSURE:
            return []
        if not ranked:
            return []
        if multi:
            ranked = sorted(ranked, key=lambda i: (-scores[i] * fit[i], i))
        best = max(fit[i] for i in ranked)
        top = max(scores[i] * fit[i] for i in ranked)
        return [
            i for i in ranked if fit[i] >= _FIT_SHARE * best and scores[i] * fit[i] >= _FAR * top
        ]

    def _matching(
        self,
        ranked: list[int],
        scores: Counter[int],
        fit: Counter[int],
        told: Counter[int],
        nouns: tuple[Counter[int], int],
        topic: list[list[set[str]]],
    ) -> list[int]:
        """문장으로 물었을 때 맞는 것만. 맨 위에 견줘 많이 떨어지는 것을 자른다."""
        clear = self._is_asked(topic, ranked[0])
        best = max(fit[i] for i in ranked)
        if best >= _UNSURE and not clear:
            # 물어본 말이 다 든 질문이 없다. 하나를 많이 말한 것보다 여럿이 든 것을 앞에 둔다
            ranked = sorted(ranked, key=lambda i: (-scores[i] * math.sqrt(fit[i]), i))
        top = max(scores[i] * fit[i] for i in ranked)
        near = [
            i for i in ranked if scores[i] * fit[i] >= _FAR * top and fit[i] >= _FIT_SHARE * best
        ]
        if best >= _UNSURE:
            if not clear and len(near) < _FEW:
                near = [i for i in ranked if i in near or fit[i] >= best / 2][:_FEW]
            return near[:_NEAR]
        # 자료에 없는 것을 물었을 수 있다. 물어본 말의 절반은 답에라도 있어야 한다
        noun_hits, noun_total = nouns
        near = [
            i
            for i in near
            if told[i] >= _UNSURE and (noun_total < 2 or noun_hits[i] >= noun_total / 2)
        ]
        alike = [i for i in near[_SURELY:] if scores[i] * fit[i] >= STRONG * top]
        return [*near[:_SURELY], *alike][:_FEW]

    def _words_of(self, query: str) -> dict[str, float]:
        """묻는 말, 어미, 조사를 뺀 찾는 말과 그 무게. 묻는 말뿐이면 그대로 둔다."""
        text = re.sub(r"몇\s+", "몇", _norm(query))
        text = _FROM_TO.sub("", _MOVE.sub(r"\1 옮기", text))
        text = _JOINED.sub(" ", _ABLE.sub(" ", _THIS_TERM.sub(" ", text)))
        found = dict(self._stem(w) for w in topic_words(text))
        about: dict[str, float] = {}
        for word, weight in found.items():
            before = next(reversed(about), "")
            if before and before + word in SYNONYMS:  # 띄어 쓴 `과 옮기는`
                del about[before]
                about[before + word] = 1.0
            elif not _ASKING.fullmatch(word):
                about[word] = weight
        if any(w in VERBS for w in about):  # `소융에서 전정으로 옮기려면`은 전과를 묻는다
            about = {w: n for w, n in about.items() if not _DEPARTMENT.match(w)}
        about = about or dict.fromkeys(_norm(query).split(), 1.0)
        # 동사와 방법, 조건 같은 보조어는 장학금, 기숙사처럼 대상이 되는 말보다 무겁지 않다
        most = max((n * self._heft(w) for w, n in about.items() if not _is_loose(w)), default=0.0)
        out: dict[str, float] = {}
        for w, n in about.items():
            if most and w in ASPECTS:
                out[w] = min(n * _LIGHT, _LIGHT * most / self._heft(w))
            elif most and _is_loose(w):
                out[w] = min(n, most / self._heft(w))
            else:
                out[w] = n
        return out

    def _heft(self, word: str) -> float:
        """드문 낱말일수록 무겁다. 긴 낱말이라고 글자 수만큼 무거워지지는 않는다."""
        grams = _grams(word)
        unseen = math.log(1 + len(self.questions))
        return sum(self._rare.get(g, unseen) for g in grams) / math.sqrt(len(grams))

    def _stem(self, word: str) -> tuple[str, float]:
        """`휴학하는데` → `휴학`. 조사는 떼고 남은 말이 자료에 있을 때만 뗀다."""
        word = re.sub(r"^몇(?=[가-힣]{2})", "", word)
        spelled = jamo(word)
        verb = next((verb for verb, stem in _VERBS if stem.match(spelled)), "")
        if verb:
            return verb, 1.0
        if len(word) == 1 or _DEPARTMENT.match(word):
            return word, _LIGHT
        bare = _NOUN_END.sub("", word)
        if len(bare) >= 2 and bare != word:
            return bare, 1.0
        bare = _VERB_END.sub("", word)
        if bare != word and not _NUMBER.fullmatch(bare):
            return (bare if len(bare) >= 2 else word), _LIGHT
        rest = _PARTICLE.sub("", bare)
        if rest != bare and rest.isascii() and len(rest) >= 1:
            return rest, (_LIGHT if len(rest) == 1 else 1.0)
        known = (len(rest) >= 2 and rest in self._words) or _NUMBER.fullmatch(rest)
        return (rest if known else bare), 1.0

    def _fits(
        self, words: dict[str, float]
    ) -> tuple[Counter[int], Counter[int], tuple[Counter[int], int]]:
        """찾는 말의 몇 할이 들어 있는지. 앞은 답에만 있는 말을 덜 친 것, 뒤는 그대로 친 것이다.

        낱말 하나라도 제대로 든 질문만 센다. 대상이 있으면 동사만 맞은 질문은 세지 않는다.
        """
        unseen = math.log(1 + len(self.questions))
        fits: Counter[int] = Counter()
        told: Counter[int] = Counter()
        noun_hits: Counter[int] = Counter()
        noun_total = 0
        about: set[int] = set()
        loosely: set[int] = set()
        whole = 0.0
        for word, weight in words.items():
            grams, same = _grams(word), [_same_grams(word)]
            covered = self._covered(word, grams)
            meant = {i for i in covered if self._is_asked(same, i)}
            short_only = (word in SHORT and word not in SHORT[word]) or is_excluded_query_word(word)
            if short_only:
                word_holders = {
                    i for i, ws in enumerate(self._all_words) if any(w.startswith(word) for w in ws)
                }
                word_said = {
                    i
                    for i, ws in enumerate(self._said_words)
                    if any(w.startswith(word) for w in ws)
                }
            else:
                word_holders = word_said = set()
            have: Counter[int] = Counter()
            for g in grams:  # 긴 낱말이라고 글자 수만큼 무거워지지 않게 한다
                value = weight * self._rare.get(g, unseen) / math.sqrt(len(grams))
                whole += value
                holders = word_holders if short_only else self._holders(g)
                for i in holders | {i for i, c in covered.items() if g in c}:
                    have[i] += 1
                    told[i] += value
                    in_question = (
                        i in word_said if short_only else g in self._said[i]
                    ) or i in meant
                    fits[i] += value * (1 if in_question else _IN_ANSWER)
            # `22학점 넘게`의 답은 그 수가 적히지 않은 `최대 학점을 넘겨 신청하면`일 수 있다
            unit_only = len(words) > 1 and _NUMBER.fullmatch(word)
            needed = 1 if unit_only else _enough(grams)
            held = covered.keys() | {i for i, n in have.items() if n >= needed}
            if _is_loose(word):
                loosely |= held
            else:
                about |= held
                if weight >= 1.0:
                    noun_total += 1
                    for i in held:
                        noun_hits[i] += 1
        held = about or loosely
        return (
            Counter({i: n / whole for i, n in fits.items() if i in held}),
            Counter({i: n / whole for i, n in told.items() if i in held}),
            (noun_hits, noun_total),
        )

    def _is_asked(self, words: list[list[set[str]]], i: int) -> bool:
        """찾는 낱말마다 그 말이나 같은 말이 질문 문장에 있다."""
        return all(
            any(g and len(g & self._asked[i]) >= STRONG * len(g) for g in same) for same in words
        )

    def _holders(self, gram: str) -> set[int]:
        return {i for i, _ in self._postings.get(gram, ())}

    def _shares(self, query: str) -> tuple[Counter[int], set[int] | None]:
        """질문마다 물어본 말의 몇 할이 들어 있는지와, 중요한 낱말이 모두 든 질문.

        자료에 없는 이름이 섞여 있으면(`운해장학재단`) 확실한 답은 없다고 본다.
        """
        unseen = math.log(1 + len(self.questions))

        def weigh(gram: str, n: int) -> float:
            return self._idf.get(gram, unseen) * min(n, 2)

        stems = [w[:-1] if len(w) >= 3 and w[-1] in _ENDINGS else w for w in _norm(query).split()]
        words = [(w, _grams(w)) for w in stems]
        weights = [sum(weigh(g, n) for g, n in grams.items()) for _, grams in words]
        whole = sum(weights) or 1.0
        share: Counter[int] = Counter()
        keyed: set[int] | None = None
        for (word, grams), weight in zip(words, weights, strict=True):
            covered = self._covered(word, grams)
            for g, n in grams.items():
                for i in self._holders(g) | {i for i, c in covered.items() if g in c}:
                    share[i] += weigh(g, n) / whole
            lead = word[:2] if len(word) >= 2 else ""
            known = lead in self._postings or any(lead in c for c in covered.values())
            if lead and not known:
                keyed = set()
            elif grams and weight >= _KEY_WORD * whole:
                rarest = max(grams, key=lambda g: self._idf.get(g, unseen))
                have = self._holders(rarest) | {i for i, c in covered.items() if rarest in c}
                keyed = have if keyed is None else keyed & have
        return share, keyed

    def _covered(self, word: str, grams: Counter[str]) -> dict[int, set[str]]:
        """줄임말을 푼 말이 든 질문은 줄임말의 글자도 가진 것으로 본다."""
        covered: dict[int, set[str]] = defaultdict(set)
        short = _shorthand(word)
        for key in _synonym_keys(word):
            part = set(grams) if key == short else set(_grams(key)) & set(grams)
            for synonym in SYNONYMS[key].split():
                pieces = _grams(synonym)
                if pieces:
                    for i in set.intersection(*(self._holders(g) for g in pieces)):
                        covered[i] |= part
        return covered
