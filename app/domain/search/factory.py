"""자료로 검색 엔진 한 벌을 짓는다."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.domain.search.engine import SearchEngine
from app.domain.search.index import FieldIndex, vocabulary
from app.domain.search.lexicon import Lexicon
from app.domain.search.normalizer import Normalizer
from app.domain.search.reader import QueryReader
from app.domain.search.speller import Speller

_NAMED = ("title", "source", "topics")  # 이 칸에 나온 낱말은 맞게 쓴 말로 본다


@dataclass(frozen=True, slots=True)
class SearchKit:
    index: FieldIndex
    reader: QueryReader
    engine: SearchEngine


def build_search(
    documents: Mapping[str, Mapping[str, str]],
    other_names: Iterable[str] = (),
    other_texts: Iterable[str] = (),
    asked: Iterable[str] = (),
) -> SearchKit:
    """`documents`는 `{번호: {칸 이름: 글}}`.

    `other_names`의 낱말도 아는 말로 삼는다. `other_texts`에 나온 말은 고치지 않는다.
    `asked`는 묻는 문장이다. 고칠 말은 여기서도 고르지만, `기숙사에서`를 낱말로 삼지는 않는다.
    """
    normalizer, lexicon = Normalizer(), Lexicon()
    clean = {
        key: {
            name: normalizer.text(text) if name in _NAMED else normalizer.passage(text)
            for name, text in fields.items()
        }
        for key, fields in documents.items()
    }
    named = (" ".join(d.get(n, "") for n in _NAMED) for d in clean.values())
    names = [normalizer.text(t) for t in other_names]
    known = vocabulary([*named, *names])
    for word in lexicon.words:
        known.setdefault(normalizer.text(word), 1)
    phrases = [normalizer.text(t) for t in asked]
    index = FieldIndex(clean)
    # 공지에는 없어도 지난 공지나 질문에 있는 말이면 맞게 쓴 말이다
    elsewhere = " / ".join([*names, *phrases, *(normalizer.text(t) for t in other_texts)])
    others = FieldIndex({"others": {"body": elsewhere}})

    def is_titled(word: str) -> bool:
        return index.has(word, in_title=True)

    def is_used(word: str) -> bool:
        return index.has(word) or others.has(word)

    reader = QueryReader(
        normalizer,
        lexicon,
        Speller(vocabulary(phrases) | known),
        known,
        is_titled,
        is_used,
    )
    return SearchKit(index, reader, SearchEngine(index, reader))
