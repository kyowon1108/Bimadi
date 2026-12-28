"""읽은 답의 가운뎃점은 보낼 때 바꾸고, 이름과 학교가 쓴 글은 그대로 둔다."""

import pytest

from app.domain.plain_words import undot, without_dots


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("기초·차상위 및 가~라 구간", "기초, 차상위 및 가~라 구간"),
        ("직전 12학점 · 80점 이상", "직전 12학점, 80점 이상"),
        ("신·편·재입학생", "신입, 편입, 재입학생"),
        ("신·편입생", "신입, 편입생"),
        ("일반대학원 석·박사", "일반대학원 석박사"),
        ("교내·외 학부생", "교내외 학부생"),
        ("화도·동해장학금 희망자는 신청·동의 필요", "화도·동해장학금 희망자는 신청, 동의 필요"),
        ("1·2학년", "1, 2학년"),
        ("학생복지팀", "학생복지팀"),
    ],
)
def test_the_dot_becomes_what_people_write(given: str, shown: str) -> None:
    assert undot(given) == shown


def test_only_what_we_wrote_changes() -> None:
    given = {
        "title": "수강정정·포기 안내",
        "summary": "정정·포기 기간",
        "deadlines": [{"label": "정정·포기", "evidence_quote": "정정·포기 3.2"}],
        "eligibility": {
            "duties": ["정정·포기 불가"],
            "details": [{"items": [{"text": "가·나"}]}],
            "glance": [{"label": "장소", "value": "가·나"}],
        },
        "body": {"blocks": [{"text": "가·나"}]},
    }
    shown = without_dots(given)
    assert (shown["title"], shown["deadlines"]) == (given["title"], given["deadlines"])
    assert shown["body"] == given["body"]
    assert shown["summary"] == "정정, 포기 기간"
    assert shown["eligibility"]["duties"] == ["정정, 포기 불가"]
    assert shown["eligibility"]["details"][0]["items"][0]["text"] == "가, 나"
    assert shown["eligibility"]["glance"] == [{"label": "장소", "value": "가, 나"}]
