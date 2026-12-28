"""검색 엔진. 부품마다 하는 일이 하나다.

`Normalizer` 글 다듬기 → `QueryReader`가 `Lexicon`(줄임말)과 `Speller`(오타)로 검색어를 읽고
→ `FieldIndex`(BM25)에서 `SearchEngine`이 찾는다. `Suggester`는 자동 완성이다.
"""

from app.domain.search.engine import SearchEngine, SearchResult
from app.domain.search.exclusions import (
    WORD_EXCLUSION_RULES,
    WordExclusionRule,
    exclusion_for_word,
    is_excluded_query_word,
)
from app.domain.search.factory import SearchKit, build_search
from app.domain.search.index import FieldIndex, Match, Place, Term, vocabulary, whole_word
from app.domain.search.lexicon import Lexicon, question_synonyms
from app.domain.search.normalizer import Normalizer, raw_spellings
from app.domain.search.policy import FilteredMatches, MatchPolicy
from app.domain.search.reader import QueryReader, Reading
from app.domain.search.speller import Speller
from app.domain.search.suggester import Suggester, Suggestion, SuggestKind

__all__ = [
    "FieldIndex",
    "FilteredMatches",
    "Lexicon",
    "Match",
    "MatchPolicy",
    "Normalizer",
    "Place",
    "QueryReader",
    "Reading",
    "SearchEngine",
    "SearchKit",
    "SearchResult",
    "Speller",
    "SuggestKind",
    "Suggester",
    "Suggestion",
    "Term",
    "WORD_EXCLUSION_RULES",
    "WordExclusionRule",
    "build_search",
    "exclusion_for_word",
    "is_excluded_query_word",
    "question_synonyms",
    "raw_spellings",
    "vocabulary",
    "whole_word",
]
