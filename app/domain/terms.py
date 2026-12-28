"""이용약관의 판. 약관을 바꿔 다시 동의를 받아야 하면 이 날짜를 올린다."""

from __future__ import annotations

# 화면의 약관(frontend/src/features/terms/version.ts)과 같아야 한다. 시험이 둘을 견준다
TERMS_VERSION = "2026-12-28"


def is_current(version: str) -> bool:
    return version == TERMS_VERSION
