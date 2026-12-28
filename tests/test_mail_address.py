"""메일 주소는 저장하되 화면에 내보내지 않는다."""

from __future__ import annotations

import json

import pytest

from app.domain.mail_address import hide_in_body, hide_in_fact, without_mail


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("문의 공학교육혁신센터 02-940-5782, a@kw.ac.kr", "문의 공학교육혁신센터 02-940-5782"),
        ("문의 인권센터 02-940-5366\na@example.com", "문의 인권센터 02-940-5366"),
        (
            "문의 02-940-5594, a@kw.ac.kr(교육혁신원 성과관리팀)",
            "문의 02-940-5594(교육혁신원 성과관리팀)",
        ),
        ("신청 문의 센터(02-940-5782, a@kw.ac.kr)", "신청 문의 센터(02-940-5782)"),
        ("문의: a@kw.ac.kr", "문의 메일 주소는 원문에서 확인"),
        ("교육과정 문의 학과(a@kw.ac.kr)", "교육과정 문의 학과 (메일 주소는 원문에서 확인)"),
        ("이메일 a@kw.ac.kr", "이메일 (주소는 원문에서 확인)"),
        ("이메일 제출: a@kw.ac.kr", "이메일 제출 (주소는 원문에서 확인)"),
        ("a@kw.ac.kr로 이메일 제출", "이메일로 제출 (주소는 원문에서 확인)"),
        (
            "서류 제출: 교수학습센터 이메일(a@kw.ac.kr)",
            "서류 제출: 교수학습센터 이메일 (주소는 원문에서 확인)",
        ),
        (
            "서류: a@kw.ac.kr·FAX 02)940-5510·화도관 116호",
            "서류: 이메일·FAX 02)940-5510·화도관 116호 (주소는 원문에서 확인)",
        ),
        ("문의 교육지원팀 02-940-5023", "문의 교육지원팀 02-940-5023"),
    ],
)
def test_a_fact_says_where_to_find_the_address(given: str, shown: str) -> None:
    assert hide_in_fact(given) == shown


def test_the_body_keeps_everything_but_the_address() -> None:
    assert hide_in_body("제출: a.b@example.com (제목에 학번)") == "제출: [이메일] (제목에 학번)"


def test_links_still_open() -> None:
    given = {
        "apply_url": "https://x.kr/?to=a@kw.ac.kr",
        "body": {"blocks": [{"rows": [[{"text": "a@kw.ac.kr", "span": 2}]]}]},
        "body_text": "문의 a@kw.ac.kr",
        "eligibility": {"details": [{"items": [{"text": "이메일 a@kw.ac.kr"}]}]},
        "bookmarked": False,
    }
    shown = without_mail(given)
    assert shown["apply_url"] == given["apply_url"]
    assert shown["body"]["blocks"][0]["rows"][0][0] == {"text": "[이메일]", "span": 2}
    assert shown["body_text"] == "문의 [이메일]"
    assert shown["bookmarked"] is False
    assert json.dumps(shown).count("@") == 1
