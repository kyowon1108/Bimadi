"""지어 둔 화면 대신 쓰는 작은 화면. 시험은 `frontend/out`에 기대지 않는다."""

from __future__ import annotations

from pathlib import Path


def write_pages(static: Path, *names: str, html: str = "<head></head>") -> Path:
    """첫 화면과 `names`의 화면을 만든다. `html`의 `{name}`에는 화면 이름이 들어간다."""
    for name in ("", *names):
        (static / name).mkdir(parents=True, exist_ok=True)
        (static / name / "index.html").write_text(html.replace("{name}", name), encoding="utf-8")
    return static
