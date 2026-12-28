"""주의 가운데 접수를 못 하게 되는 조건을 가린다. 요약에서 접지 않고 보인다.

세 가지만 고른다. 접수 시간에서 빠지는 때, 접수 길의 제한, 신청하기 전에 다른 사람에게 받아야 하는
것이다. 뽑힌 뒤의 일과 일부 학생에게만 걸리는 일은 고르지 않는다. 확실하지 않으면 접어 둔다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

_APPLY = r"(?:(?<!실)제출|접수|신청|지원|응모)"  # `실제출석일수`는 제출이 아니다
_WAY = (
    r"(?:등기\s*우편|우편|택배|퀵|이메일|e-?mail|전자\s*우편|메일|팩스|fax|방문|현장|대면|대리(?:인)?"
    r"|전화|모바일|태블릿|오프라인|온라인|인터넷|홈페이지|누리집|링크|클라우드)"
)
_NO = r"(?:불가|불인정|금지|안\s*(?:됨|받|함)|받지\s*않|인정하지\s*않)"
_ASIDE = r"(?:\([^)]*\))?"

# 접수가 아니라 묻는 일, 돌려받거나 떼는 일, 이미 낸 뒤나 마감이 지난 뒤의 일이다
_NOT_APPLYING = re.compile(
    r"문의|질문|수령|발급|교부|환불|반환|반납|수정|변경|취소|철회|포기|정정|(?<!불)합격|선발\s*후|후속"
    r"|권장|장학금?\s*신청서|마감\s*(?:시간|시각)?\s*이후|기간\s*외|(?:출국|입국|이수|시작|입사)\s*전"
)
# `복학예정자는`, `희망자는`, `박사과정은`. 신청하는 사람 모두를 부르는 말은 뺀다
_THEY = (
    r"(?:(?<!신청)(?<!지원)(?<!응모)(?<!응시)(?<!참가)(?<!제출)자|생|팀|병|과정|학번|외국인|타교|타\s*학과)"
    rf"{_ASIDE}\s*"
)
_SOME = re.compile(rf"{_THEY}(?:은|는|외|이전|이후|의\s*경우|에\s*한해|만)(?![가-힣])")
# 근거에는 긴 문장이 통째로 온다. 누구의 일인지 밝힌 말만 본다(`외국인 학생은 인터넷 신청 불가`)
_SOME_IN_QUOTE = re.compile(rf"{_THEY}(?:은|는|의\s*경우)(?![가-힣])")
# 맨 앞에서 무엇을 두고 말하는가. 서류나 접수가 아니면 한 갈래만의 일이다(`유급복학은`)
_ABOUT = re.compile(rf"^([^,(]{{1,24}}?){_ASIDE}(?<!에)(?<!또)(?:은|는)\s")
_WHOLE = re.compile(
    rf"(?:서류|신청서|지원서|원서|추천서|서약서|심사서|원본|작|것|시간|모두|누구나|(?:신청|지원|응모|응시|참가|제출)자|날인|서명|{_APPLY}|{_WAY})$",
    re.I,
)
_IF = re.compile(r"경우|할\s*때|(?<![가-힣])시(?![가-힣])")

_CLOSED = re.compile(
    rf"(?:점심|주말|공휴일|휴일|토요일|일요일|(?:접수|신청)\s*중단|\d\s*[~∼-]\s*\d+\s*시).*"
    rf"(?:제외|중단|휴무|{_NO})|(?:접수|신청|제출)\s*시간.*점심"
)
_DAYS_BEFORE = re.compile(r"\d\s*일\s*(?:전|이내)|포함")
_WAY_SHUT = re.compile(
    rf"{_WAY}{_ASIDE}(?:[\s,·/]|및|이나|나|과|와|모두|개별|기타|방법의|외|입사|사본|스캔본|{_APPLY}|{_WAY})*"
    rf"{_APPLY}?{_ASIDE}(?:은|는|도|을|를)?\s*{_NO}",
    re.IGNORECASE,
)
_ONE_WAY = re.compile(
    rf"{_WAY}\s*(?:원본\s*)?{_APPLY}만(?![가-힣])|{_WAY}(?:으?로)?만\s[^.;]*{_APPLY}"
    rf"|{_WAY}\s*{_APPLY}(?:으?로)만",
    re.IGNORECASE,
)
_ARRIVES = re.compile(r"도착\s*분|도착\s*(?:한|된)\s*(?:것|서류)|(?:까지|안에|내)\s*도착해야")
_IN_PERSON = re.compile(
    rf"대리(?:인)?\s*{_APPLY}?\s*{_NO}|(?:반드시|꼭)[^.;]*본인이?\s*직접\s*(?:방문\s*)?{_APPLY}"
)

# 보호자의 서명은 미성년자에게만 걸리는 일이 많아 넣지 않는다
_SOMEONE = r"(?:교수|학과장|학장|\(부\)장|기관장|총장|추천[자인]|추천서?[^.;]*받)"
_SIGNED = r"(?:(?<!전자)서명|날인|직인|추천(?!권|\s*채용)(?:서|사유)?|승인|허가)"
_BEFOREHAND = re.compile(
    rf"(?:미리|먼저|사전에?|{_APPLY}\s*전에?|그\s*전에)[^.;]*{_SIGNED}|{_SIGNED}[^.;]*(?:미리|먼저|사전)"
    rf"|(?:신청서|지원서|원서|추천서|계획서|기술서)[^.;]*{_SIGNED}[^.;]*(?:필요|필수|받(?!아도))"
)


def blocks_applying(text: str, quote: str = "") -> bool:
    """이것을 모르면 접수하지 못하는가. `quote`는 이 말의 근거가 된 원문이다."""
    about = _ABOUT.search(text)
    if _SOME.search(text) or _SOME_IN_QUOTE.search(quote):
        return False
    if about and not _WHOLE.search(about[1]):
        return False
    if _CLOSED.search(text) and re.search(rf"{_APPLY}|방문", text):
        return _DAYS_BEFORE.search(text) is None
    if _NOT_APPLYING.search(text):
        return False
    if _WAY_SHUT.search(text) and re.search(rf"{_APPLY}|서류", text):
        return True
    if any(rule.search(text) for rule in (_ONE_WAY, _ARRIVES, _IN_PERSON)):
        return True
    needs = _BEFOREHAND.search(text) and re.search(_SOMEONE, text)
    return bool(needs) and _IF.search(text) is None


# 찾아가서 내는 곳. `문의`와 전자민원은 전화를 받거나 화면이 열려 있는 시간이다
_COUNTER = re.compile(r"방문|사무실|교학팀|\d\s*호(?![가-힣])")
_NOT_COUNTER = re.compile(r"문의|전자민원|배정|운영사무|주차|온라인")


def tells_closing(duty: str) -> bool:
    """접수 시간에서 빠지는 때를 말하는 주의인가."""
    return _CLOSED.search(duty) is not None


def closes_the_counter(place: str) -> bool:
    """접수처의 말이 문을 닫는 때도 말하는가. `사무실 10~16시(점심 12~13시 제외)`가 그렇다."""
    if _NOT_COUNTER.search(place):
        return False
    return bool(_COUNTER.search(place) and re.search("점심|주말|공휴일", place))


def is_told_by(method: str, text: str, *, has_button: bool) -> bool:
    """신청 방법이나 신청하러 가는 단추에서 이미 보이는 말인가. `온라인 접수만 가능`이 그렇다.

    단추가 있으면 방법은 접혀 있고, 단추가 곧 온라인이다. 다른 조건도 적힌 말은 되풀이가 아니다.
    """
    only = _ONE_WAY.search(text)
    # `온라인 지원만 하면 불합격`은 하나를 더 하라는 말이다
    if only is None or len(_clauses(text)) > 1 or re.search(rf"{_NO}|만\s*하[고면]", text):
        return False
    if any(rule.search(text) for rule in (_CLOSED, _ARRIVES, _IN_PERSON, _BEFOREHAND)):
        return False
    way = re.match(_WAY, only.group(), re.IGNORECASE)
    if way is None or (
        has_button and way.group() not in ("온라인", "인터넷", "홈페이지", "누리집")
    ):
        return False
    steps = method.split("→")
    return any(way.group() in step and re.search(_APPLY, step) for step in steps)


# 길과 때만 남기고 견준다. `불가`, `만`, `제외`와 숫자가 하나라도 다르면 다른 조건이다
_COMMON = re.compile(
    rf"{_APPLY}|시간|서류|가능|인정|반드시|필수|필요|중(?![가-힣])|(?:[은는이을를에의]|(?<!불)가)\s"
)


def repeats(texts: Sequence[str]) -> set[int]:
    """앞뒤의 다른 줄이 마디째 똑같이 말한 줄의 차례.

    사람이 두 조건을 한 줄로 고쳐 넣으면 전에 읽은 두 줄이 남는다. 조금이라도 다르면 남겨 둔다.
    """
    said = [{_core(clause) for clause in _clauses(t)} - {()} for t in texts]
    dropped: set[int] = set()
    for i, mine in enumerate(said):
        others = (j for j in range(len(said)) if j != i and j not in dropped)
        if mine and any(mine <= said[j] and (mine != said[j] or j < i) for j in others):
            dropped.add(i)
    return dropped


def _clauses(text: str) -> list[str]:
    """괄호 밖의 쉼표로 나눈 마디."""
    return re.split(r",\s*(?![^(]*\))", text)


def _core(clause: str) -> tuple[str, ...]:
    words = re.findall(r"[가-힣]+|[A-Za-z]+|\d+(?::\d+)?", _COMMON.sub(" ", clause + " "))
    return tuple(sorted(words))
