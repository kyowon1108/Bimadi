from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.domain.originals import readable_url
from app.domain.questions import Question, Source

MAIN = "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=45044"
JOB = "https://www.kw.ac.kr/ko/life/job.jsp?BoardMode=view&DUID=50384"
DEPT = "https://ei.kw.ac.kr/community/notice.php?BoardMode=view&UID=1"
TODAY = date(2026, 12, 29)


@pytest.mark.parametrize(
    ("url", "posted_at", "is_kept"),
    [
        (MAIN, "2025-12-30", True),
        (MAIN, "2025-12-30T09:00:00", True),
        (MAIN, "2025-12-29", False),
        (MAIN, "2023-01-31", False),
        (JOB, "2023-01-31", True),  # 취업게시판은 오래된 글도 남아 있다
        (DEPT, "2018-03-02", True),
        (MAIN, "", True),  # 날짜를 모르면 막지 않는다
    ],
)
def test_the_school_empties_its_own_notices_after_a_year(
    url: str, posted_at: str, is_kept: bool
) -> None:
    assert readable_url(url, posted_at, TODAY) == (url if is_kept else "")


def test_a_link_goes_away_by_itself_as_days_pass() -> None:
    days = [TODAY + timedelta(days=n) for n in range(3)]
    assert [bool(readable_url(MAIN, "2025-12-31", day)) for day in days] == [True, True, False]


def test_an_answer_keeps_the_name_of_an_emptied_notice_without_the_link() -> None:
    cited = (
        Source("16기 모집", MAIN, "2025-02-28"),
        Source("17기 모집", MAIN, "2026-02-20"),
        Source("학칙", "https://rule.kw.ac.kr/lmxsrv/law/lawFullView.do?SEQ=1", "2019-03-01"),
    )
    ask = Question(
        "q",
        "학교생활",
        ("봉사대는 언제 뽑나요?",),
        "3월입니다.",
        (),
        "",
        "",
        "",
        cited,
        "",
        True,
        "",
    )
    shown = ask.to_dict(TODAY, {})["sources"]
    assert [s["title"] for s in shown] == ["16기 모집", "17기 모집", "학칙"]
    assert [bool(s["url"]) for s in shown] == [False, True, True]
