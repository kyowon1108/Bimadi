"""공지를 읽을 때 AI에게 주는 지시문과 답의 모양."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from app.domain.earlier_reading import LeftOut
from app.domain.eligibility import About, Glance, Role, Slot
from app.domain.notice import DeadlineKind, NoticePurpose

_PROMPTS = Path(__file__).with_name("prompts")
SYSTEM = (_PROMPTS / "system.txt").read_text(encoding="utf-8")
RECHECK = (_PROMPTS / "recheck.txt").read_text(encoding="utf-8")
FILL_EVERY_SLOT = "위 공지를 읽고 규칙대로 모든 칸을 채운다."

AGAIN = """이 공지를 전에 한 번 읽은 값이다. 원문이 아니라 확인 목록이다.
- 번호마다 원문에서 찾아보고, 맞으면 conditions, details, duties 가운데 맞는 칸에 빠뜨리지 않고
  담는다. 덜 중요해 보여도 빼지 않는다. 자리가 모자라면 비슷한 것을 한 줄로 묶는다. 뜻이 덜 담긴
  말은 규칙대로 고쳐 쓴다.
- 담지 않은 것은 모두 left_out에 번호와 까닭을 적는다. 다른 줄과 묶었으면 `다른 줄에 담음`,
  날짜·금액·방법에 있으면 `다른 칸에 담음`, 원문을 다시 찾아도 없으면 `원문에 없음`이다.
- 이 목록에 없는 것도 원문에 있으면 담는다."""

_STRING = {"type": "string"}
_SOURCE = {"type": "string", "enum": ["body", "attachment", "image"]}


def _one_of(kinds: type[StrEnum]) -> dict:
    return {"type": "string", "enum": [k.value for k in kinds]}


def _list_of(**fields: dict) -> dict:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "additionalProperties": False,
            "required": list(fields),
            "properties": fields,
        },
    }


_FACTS = {
    "conditions": {
        "quote": _STRING,
        "source": _SOURCE,
        "role": _one_of(Role),
        "text": _STRING,
        "program": _STRING,
        "about": _one_of(About),
        "values": {"type": "array", "items": _STRING},
        "when": {"type": "string", "enum": ["now", "later", "unsure"]},
    },
    "details": {
        "quote": _STRING,
        "source": _SOURCE,
        "slot": _one_of(Slot),
        "text": _STRING,
        "program": _STRING,
    },
    "duties": {"quote": _STRING, "source": _SOURCE, "text": _STRING},
    "deadlines": {
        "label": _STRING,
        "kind": _one_of(DeadlineKind),
        "starts_at": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "ends_at": _STRING,
        "time_zone": _STRING,
        "is_dept_priority": {"type": "boolean"},
        "source": _SOURCE,
        "evidence_quote": _STRING,
    },
}


def _object(**fields: dict) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(fields),
        "properties": fields,
    }


# 답은 적힌 차례대로 쓰인다. 사실을 먼저 뽑고 요약을 나중에 쓰게 한다
SCHEMA = _object(
    # 읽는 학생이 하려는 일. 이것을 먼저 정해야 앞에 세울 줄과 길이가 맞는다
    intent={"type": "string", "enum": ["choose", "do", "know", "news"]},
    programs=_list_of(name=_STRING, benefit_text=_STRING, open_to=_STRING),
    **{name: _list_of(**fields) for name, fields in _FACTS.items()},
    glance=_list_of(quote=_STRING, source=_SOURCE, kind=_one_of(Glance), text=_STRING),
    ended_quote=_STRING,
    benefit_text=_STRING,
    apply_method=_STRING,
    apply_url=_STRING,
    eligibility_summary=_STRING,
    summary=_STRING,
    topics={"type": "array", "items": _STRING},
    purpose=_one_of(NoticePurpose),
    is_spam={"type": "boolean"},
    poster_number={"type": "integer"},
    left_out=_list_of(number={"type": "integer"}, why=_one_of(LeftOut)),
)

# 두 번째 질문: 첫 답과 같은 꼴에 어느 줄에서 나왔는지와 바꿀 옛말을 더한다
SECOND_SCHEMA = _object(
    **{
        name: _list_of(number={"type": "integer"}, replaces=_STRING, **fields)
        for name, fields in _FACTS.items()
    },
    nothing=_list_of(
        number={"type": "integer"},
        why={"type": "string", "enum": ["said", "unrelated", "misread"]},
    ),
)


def notice_block(
    *,
    title: str,
    board: str,
    department: str,
    posted_at: str,
    body: str,
    attachments: list[tuple[str, str]],
) -> str:
    """공지 한 건을 시키는 말과 섞이지 않게 싼다."""
    files = "".join(
        f'<attachment name="{name}">\n{text}\n</attachment>\n' for name, text in attachments
    )
    return (
        f"<notice>\n<title>{title}</title>\n<board>{board}</board>\n"
        f"<department>{department}</department>\n<posted_at>{posted_at}</posted_at>\n"
        f"<body>\n{body}\n</body>\n{files}</notice>"
    )
