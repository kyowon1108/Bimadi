"""요청이 들어온 우리 주소를 알아보고 화면별 공유 태그를 만든다."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

from starlette.requests import Request

from app.domain.deadline_text import due_text
from app.domain.mail_address import hide_in_fact
from app.domain.plain_words import undot
from app.domain.questions import split_answer

if TYPE_CHECKING:
    from app.container import AppContainer

KAKAO_CALLBACK = "/api/v1/auth/kakao/callback"
KST = ZoneInfo("Asia/Seoul")
NOT_FOUND_FILES = frozenset(
    {
        "404",
        "404.html",
        "404/index.html",
        "_not-found",
        "_not-found.html",
        "_not-found/index.html",
    }
)
_EXPECTED_MONTH = re.compile(r"\d{1,2}월 예정")

MAX_QUERY = 100  # `/api/v1/search`가 받는 길이


@dataclass(frozen=True, slots=True)
class ShareMeta:
    """메신저 미리보기와 문서 제목에 넣을 값. 찾은 자료의 글만 담는다."""

    title: str
    description: str | None
    url: str


def _clean_line(text: str) -> str:
    return " ".join(undot(hide_in_fact(text)).split())


def notice_share(
    container: AppContainer, base_url: str, notice_id: str, now: datetime | None = None
) -> ShareMeta | None:
    clean_id = notice_id.strip()
    if not clean_id:
        return None
    notice = container.notice_repo.get_by_id(clean_id)
    if notice is None or notice.is_ad:
        return None
    at = now or datetime.now(KST).replace(tzinfo=None)
    desc = _clean_line(notice.share_text(at)) or None
    return ShareMeta(
        title=f"{_clean_line(notice.title)} | 비마디",
        description=desc,
        url=f"{base_url}/notices/{quote(notice.id, safe='')}",
    )


def question_share(container: AppContainer, base_url: str, question_id: str) -> ShareMeta | None:
    clean_id = question_id.strip()
    if not clean_id:
        return None
    found = container.questions.detail(clean_id)
    if found is None:
        return None
    title = f"{_clean_line(str(found['question']))} | 비마디"
    if not found.get("sure", True):
        first_diff, _ = split_answer(str(found.get("differs") or ""))
        line = first_diff or str(found.get("conclusion") or "")
    else:
        shape = found.get("shape")
        short = str(shape.get("short") or "").strip() if isinstance(shape, dict) else ""
        line = short or str(found.get("conclusion") or "")
    desc = _clean_line(line) or None
    return ShareMeta(
        title=title,
        description=desc,
        url=f"{base_url}/ask/view/?id={quote(str(found['id']), safe='')}",
    )


def _situation_date_text(situation: dict[str, object], now: datetime) -> str | None:
    when = situation.get("when")
    if isinstance(when, dict) and when.get("ends_at"):
        parts = when.get("parts")
        ends_at = str(when["ends_at"])
        if isinstance(parts, list) and len(parts) > 1:
            starts = str(when.get("starts_on") or "")[:10] or None
            date_text = due_text(starts, ends_at[:10], now)
        else:
            starts = str(when.get("starts_at") or "").strip() or None
            date_text = due_text(starts, ends_at, now)
        note = _clean_line(str(when.get("note") or ""))
        return f"{note}, {date_text}" if note else date_text
    big = str(situation.get("big") or "").strip()
    if _EXPECTED_MONTH.fullmatch(big):
        return big
    return None


def theme_share(
    container: AppContainer,
    base_url: str,
    theme_id: str,
    case_id: str = "",
    now: datetime | None = None,
) -> ShareMeta | None:
    clean_id = theme_id.strip()
    clean_case = case_id.strip()
    if not clean_id or not container.themes.has(clean_id):
        return None
    at = now or datetime.now(KST).replace(tzinfo=None)
    detail = container.themes.detail(clean_id, None, today=at.date())
    found_theme_id = str(detail["id"])
    raw_situations = detail.get("situations")
    situations = (
        [s for s in raw_situations if isinstance(s, dict)]
        if isinstance(raw_situations, list)
        else []
    )

    if situations:
        if clean_case:
            chosen = next((s for s in situations if str(s.get("id")) == clean_case), None)
            if chosen is None:
                return None
            url = (
                f"{base_url}/theme/?id={quote(found_theme_id, safe='')}"
                f"&case={quote(str(chosen['id']), safe='')}"
            )
        else:
            chosen = situations[0]
            url = f"{base_url}/theme/?id={quote(found_theme_id, safe='')}"
        tab = _clean_line(str(chosen.get("tab") or detail["title"]))
        return ShareMeta(
            title=f"{tab} | 비마디",
            description=_situation_date_text(chosen, at),
            url=url,
        )

    if clean_case:
        return None
    raw_dates = detail.get("dates")
    dates = [d for d in raw_dates if isinstance(d, dict)] if isinstance(raw_dates, list) else []
    desc: str | None = None
    if dates and dates[0].get("ends_on"):
        d0 = dates[0]
        starts = str(d0.get("starts_on") or "").strip() or None
        date_text = due_text(starts, str(d0["ends_on"]), at)
        name = _clean_line(str(d0.get("name") or ""))
        desc = f"{name} {date_text}".strip() or None
    theme_title = _clean_line(str(detail["title"]))
    return ShareMeta(
        title=f"{theme_title} | 비마디",
        description=desc,
        url=f"{base_url}/theme/?id={quote(found_theme_id, safe='')}",
    )


def moved_search_address(rel_path: str, query_string: str) -> str | None:
    """옛 찾기 주소(`/list/?q=…`, `/ask/?q=…`)를 `/search/`로 바꾼다."""
    normalized = rel_path.removesuffix("/index.html").removesuffix(".html").strip("/")
    if normalized not in {"list", "ask"} or not query_string:
        return None
    params = dict(parse_qsl(query_string, keep_blank_values=True))
    if "stay" in params or params.get("kakao") == "terms":
        return None
    q = params.get("q", "").strip()[:MAX_QUERY]
    if not q:
        return "/search/" if params.get("focus") == "search" else None

    out: list[tuple[str, str]] = [("q", q)]
    exact = params.get("exact", "").strip().lower()
    if exact in {"1", "true"}:
        out.append(("exact", "1"))

    if normalized == "ask":
        raw_tab = params.get("tab", "").strip()
        if raw_tab in {"ask", "guide"}:
            out.append(("tab", "ask"))
        elif raw_tab in {"past", "notice"}:
            out.append(("tab", raw_tab))
        return f"/search/?{urlencode(out)}"

    raw_tab = params.get("tab", "").strip()
    purpose = params.get("purpose", "").strip()
    scope = params.get("scope", "").strip()
    department = params.get("department", "").strip()
    sort = params.get("sort", "").strip()
    view = params.get("view", "").strip()
    page = params.get("page", "").strip()
    opened = params.get("open", "").strip()

    kept_notice_filters: list[tuple[str, str]] = []
    if purpose and purpose != "all":
        kept_notice_filters.append(("purpose", purpose))
    if scope in {"dept", "college", "hq"}:
        kept_notice_filters.append(("scope", scope))
        if scope in {"dept", "college"} and department:
            kept_notice_filters.append(("department", department))
    if view == "upcoming":
        kept_notice_filters.append(("view", "upcoming"))
    elif sort in {"match", "deadline", "recent"}:
        kept_notice_filters.append(("sort", sort))

    target_tab = ""
    if raw_tab in {"ask", "guide"}:
        target_tab = "ask"
    elif raw_tab == "past":
        target_tab = "past"
    elif raw_tab == "notice" or kept_notice_filters:
        target_tab = "notice"

    if target_tab:
        out.append(("tab", target_tab))
    if target_tab == "notice":
        out.extend(kept_notice_filters)
        if page.isdigit() and int(page) > 1:
            out.append(("page", page))
    elif target_tab == "past" and page.isdigit() and int(page) > 1:
        out.append(("page", page))
    if opened:
        out.append(("open", opened))

    return f"/search/?{urlencode(out)}"


def page_share(
    container: AppContainer, base_url: str, rel_path: str, request: Request
) -> ShareMeta | None:
    """정적 화면 경로(`notice`, `ask/view`, `theme`)에 붙은 쿼리로 공유 태그를 찾는다."""
    normalized = rel_path.removesuffix("/index.html").strip("/")
    params = request.query_params
    if normalized == "notice":
        return notice_share(container, base_url, params.get("id", ""))
    if normalized == "ask/view":
        return question_share(container, base_url, params.get("id", ""))
    if normalized == "theme":
        return theme_share(container, base_url, params.get("id", ""), params.get("case", ""))
    return None


class SiteAddresses:
    def __init__(
        self,
        kakao_redirect_uri: str,
        urls: Sequence[str],
        *,
        base: str = "",
        old: Sequence[str] = (),
    ) -> None:
        """모르는 주소로 온 요청에는 `kakao_redirect_uri`를 쓴다. 지어낸 Host를 넘기지 않는다.

        `base`가 옛 주소가 아니게 되면 옛 주소(`old`)로 온 화면을 `base`로 넘긴다.
        """
        self.base = base
        self._old = {} if base in old else {urlsplit(url).netloc: url for url in old}
        self._default_callback = kakao_redirect_uri
        self._callbacks = {urlsplit(url).netloc: f"{url}{KAKAO_CALLBACK}" for url in urls}
        self._callbacks[urlsplit(kakao_redirect_uri).netloc] = kakao_redirect_uri

    def kakao_callback(self, request: Request) -> str:
        """로그인을 시작한 주소로 돌아와야 상태 쿠키가 맞는다. 토큰을 바꿀 때도 같아야 한다."""
        host = request.headers.get("host", "").lower()
        return self._callbacks.get(host, self._default_callback)

    def has_moved(self, request: Request) -> bool:
        """이 요청이 이제는 쓰지 않는 옛 주소로 왔는가."""
        return request.headers.get("host", "").lower() in self._old

    def came_from_old(self, request: Request) -> str:
        """어느 옛 주소의 화면에서 넘어왔는가. 이 머리글은 다른 사이트의 화면이 지어낼 수 없다."""
        came = urlsplit(request.headers.get("referer", ""))
        return self._old.get(came.netloc.lower(), "") if came.scheme == "https" else ""

    @staticmethod
    def tailscale_user(request: Request) -> str:
        """Tailscale이 붙인 이름. Cloudflare를 지나온 요청의 것은 지어낼 수 있어 믿지 않는다."""
        host = request.headers.get("host", "").lower().partition(":")[0]
        if host == "bimadi.app" or host.endswith(".bimadi.app") or "cf-ray" in request.headers:
            return ""
        return request.headers.get("Tailscale-User-Login") or ""
