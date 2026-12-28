"""시험이 함께 쓰는 것. `test_*.py`는 서로를 부르지 않고 여기 것을 쓴다.

ai: 답을 정해 둔 AI. clock: 시험이 보는 시계. notices: 공지와 마감. pages: 작은 화면.
people: 가입, 로그인, 찜. push: 알림을 보내지 않고 모아 두는 발송기. term: `이번 학기 할 일`.
"""

import pytest

# 여기 적힌 assert도 무엇이 달랐는지 보인다
pytest.register_assert_rewrite(
    *(f"{__name__}.{name}" for name in ("ai", "notices", "pages", "people", "push", "term"))
)
