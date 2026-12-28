"""개인 연락처와 식별 번호를 가린다. AI에 보낼 때와 저장할 때 같이 쓴다."""

from __future__ import annotations

import re
from typing import Any

# 학교 메일은 신청서를 내는 주소라 남긴다.
_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@(?!(?:[A-Za-z0-9-]+\.)*kw\.ac\.kr(?![A-Za-z0-9.-]))[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
)
# 앞 여섯 자리가 생년월일일 때만. `300000-1500000` 같은 금액은 두고 본다
_RRN_RE = re.compile(r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\s*-\s*[1-8]\d{6}(?!\d)")
_MOBILE_RE = re.compile(r"(?<!\d)01[016789][-\s.)]{0,2}\d{3,4}[-\s.]?\d{4}(?!\d)")
_STUDENT_ID_RE = re.compile(r"(학번|수험번호|사번)\s*[:：]?\s*\d{6,12}")
# 앞말 없이 적힌 학번(입학 연도로 시작하는 열 자리). 주소 속 숫자는 두고 본다
_BARE_STUDENT_ID_RE = re.compile(r"(?<![\d=/&_.-])20[0-3]\d{7}(?![\d_])")
_DIGITS_RE = re.compile(r"\d[\d\s-]*\d")
_LONG_DIGITS_RE = re.compile(r"\d{6,}")
_ID_HEAD_RE = re.compile(r"학번|수험번호|사번|주민")


class PiiRedactor:
    """교내 대표번호(02-940-xxxx)와 학교 메일은 두고 개인 연락처와 식별 번호만 가린다."""

    def redact_blocks(self, page: dict[str, Any] | None) -> list[dict[str, Any]]:
        """본문의 문단과 표를 가린다. 저장할 때와 AI에 보낼 글을 만들 때 같이 쓴다."""
        out: list[dict[str, Any]] = []
        for block in (page or {}).get("blocks", []):
            if "rows" not in block:
                out.append({"text": self.redact(block["text"])})
                continue
            texts = self.redact_rows([[c["text"] for c in row] for row in block["rows"]])
            rows = [
                [{**c, "text": t} for c, t in zip(row, masked, strict=True)]
                for row, masked in zip(block["rows"], texts, strict=True)
            ]
            out.append({"rows": rows})
        return out

    def redact_rows(self, rows: list[list[str]]) -> list[list[str]]:
        """표를 가린다. `학번 | 20261234`처럼 이름과 값, 또는 번호가 여러 칸으로 나뉜 것도 본다."""
        out = [[self.redact(c) for c in row] for row in rows]
        for row in out:
            for size in (2, 3, 4):
                for i in range(len(row) - size + 1):
                    part = [c.strip() for c in row[i : i + size]]
                    if not all(part) or not any(re.search(r"\d", c) for c in part):
                        continue
                    if any(self.redact(s.join(part)) != s.join(part) for s in ("\n", "-")):
                        row[i : i + size] = [_DIGITS_RE.sub("[번호]", c) for c in part]
        heads = out[0] if out else []
        hidden = {i for i, head in enumerate(heads) if _ID_HEAD_RE.search(head)}
        for row in out[1:]:
            if len(row) == len(heads):
                for i in hidden:
                    row[i] = _LONG_DIGITS_RE.sub("[번호]", row[i])
        return out

    def redact(self, text: str) -> str:
        out = _EMAIL_RE.sub("[이메일]", text or "")
        out = _RRN_RE.sub("[주민번호]", out)
        out = _MOBILE_RE.sub("[연락처]", out)
        out = _STUDENT_ID_RE.sub(r"\1 [번호]", out)
        out = _BARE_STUDENT_ID_RE.sub("[번호]", out)
        return out
