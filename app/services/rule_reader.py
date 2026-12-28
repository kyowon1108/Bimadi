"""학교 규정을 날마다 한 번 읽어 재수강 답의 근거를 새로 고친다.

규정 두 개와 교육지원팀 안내 두 쪽만 본다. 읽었는데 찾던 조항이 없으면 저장한 것을 지워
답 카드가 옛 규정으로 답하지 않게 하고, 그날은 다시 묻지 않는다. 서버가 응답하지 않으면
저장한 것을 두고 그 서버에는 1, 2, 4시간 뒤에 다시 묻는다.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.adapters.ai.redactor import PiiRedactor
from app.adapters.crawler.politeness_gate import CatchUpGate, ServerPolitenessGate
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.db.rule_repository import SqliteRuleRepository
from app.domain.school_rules import (
    ENROLL,
    GUIDE,
    LAW,
    LAW_RESULT,
    OFFICE,
    RuleAnswer,
    RuleText,
    answer,
    find_article,
    find_guide,
    find_office,
)
from app.services._sync_support import StreamFetchResult, decode_html_bytes, stream_validated_url
from app.services.sync_service import USER_AGENT

KST = ZoneInfo("Asia/Seoul")
RETRY_S = 3600.0
WAIT, FAILED, DONE = "wait", "failed", "done"  # 서버 차례가 아님, 읽지 못함, 읽음
KEEP_DAYS = 30  # 이만큼 다시 확인하지 못한 규정으로는 답하지 않는다
_LAW_VIEW = "https://rule.kw.ac.kr/lmxsrv/law/lawFullView.do?SEQ={seq}"
_LAW_TEXT = "https://rule.kw.ac.kr/lmxsrv/law/lawFullContent.do?SEQ={seq}&SEQ_HISTORY={history}"
_GUIDE_URL = "https://www.kw.ac.kr/ko/life/bachelor_info05.jsp"
_OFFICE_URL = "https://www.kw.ac.kr/ko/department/view.jsp?hpage=intro_0004"
# 재수강을 말하는 조가 여럿이다. 횟수를 정한 조가 근거다
_redactor = PiiRedactor()
_RETAKE = "회에 한하여 재수강"
DAILY_CAP = 40  # 규정 서버에 하루 동안 묻는 횟수. 다시 켜도 이어서 센다
EDITION_DAYS = 4  # 답이 인용한 규정 스무 개의 판 번호는 나흘마다 본다


class RuleReader:
    def __init__(
        self,
        repo: SqliteRuleRepository,
        guard: AllowlistedUrlGuard,
        gate: ServerPolitenessGate,
        *,
        counter: SqliteDailyCounter,
        editions: SqliteQuestionRepository | None = None,
        cited: Callable[[], set[int]] = set,
        fetch: Callable[[str], StreamFetchResult] | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._repo = repo
        self._counter = counter
        self._editions = editions
        self._cited = cited
        self._guard = guard
        self._gate = CatchUpGate(gate)
        self._fetch = fetch or self._download
        self._now = now
        self._later: dict[str, float] = {}  # 다 읽은 것을 다시 볼 때
        self._resting: dict[str, float] = {}  # 응답하지 않은 서버에 다시 물을 때
        self._fails: dict[str, int] = {}
        self._asked = ""  # 마지막으로 읽은 서버
        self._jobs: dict[str, tuple[tuple[str, ...], Callable[[str], str]]] = {
            "law": ((LAW, LAW_RESULT), self._read_law),
            "enroll": ((ENROLL,), self._read_enroll),
            "guide": ((GUIDE,), self._read_guide),
            "office": ((OFFICE,), self._read_office),
        }

    def _today(self) -> date:
        return datetime.fromtimestamp(self._now(), KST).date()

    def answer(self, query: str) -> RuleAnswer | None:
        oldest = (self._today() - timedelta(days=KEEP_DAYS)).isoformat()
        texts = {k: t for k, t in self._repo.all().items() if t.checked_on >= oldest}
        return answer(query, texts)

    def step(self) -> str:
        """오늘 아직 안 본 것 하나를 읽는다. 읽은 이름을, 볼 것이 없으면 빈 글자를 준다."""
        today = self._today().isoformat()
        saved = self._repo.all()
        for name, (keys, read) in self._jobs.items():
            if all(k in saved and saved[k].checked_on == today for k in keys):
                continue
            if self._try(name, lambda read=read: read(today)):
                return name
        return self._check_edition()

    def _try(self, name: str, read: Callable[[], str]) -> bool:
        """쉴 때가 아니면 읽는다. 서버에 물었으면 참."""
        if self._now() < self._later.get(name, 0.0):
            return False
        # 읽다가 예외가 나도 곧바로 되풀이하지 않게 먼저 적는다
        self._later[name] = self._now() + RETRY_S
        result = read()
        if result == DONE:  # 열리기만 하고 찾던 것이 없으면 아직 나은 것이 아니다
            self._fails.pop(self._asked, None)
        if result == WAIT:
            self._later.pop(name)
            return False
        if result == DONE or name.startswith("edition-"):
            midnight = datetime.combine(self._today() + timedelta(days=1), datetime.min.time(), KST)
            self._later[name] = midnight.timestamp()
        return True

    def _rest(self, server: str) -> None:
        """한 쪽이 안 열리면 같은 서버의 다른 쪽도 묻지 않는다."""
        fails = self._fails.get(server, 0)
        self._fails[server] = fails + 1
        self._resting[server] = self._now() + RETRY_S * 2 ** min(fails, 2)

    def _check_edition(self) -> str:
        """질문의 답이 인용한 규정 하나가 개정됐는지 판 번호로 본다."""
        if self._editions is None:
            return ""
        due = (self._today() - timedelta(days=EDITION_DAYS)).isoformat()
        known = self._editions.editions()
        for seq in sorted(self._cited(), key=lambda s: known.get(s, (0, ""))[1]):
            name = f"edition-{seq}"
            if known.get(seq, (0, ""))[1] > due:
                continue
            if self._try(name, lambda seq=seq: self._read_edition(seq)):
                return name
        return ""

    def _read_edition(self, seq: int) -> str:
        view = self._page(_LAW_VIEW.format(seq=seq))
        if view is None:
            return WAIT
        if self._save_edition(seq, view):
            return DONE
        self._rest(self._guard.server_group(_LAW_VIEW))
        return FAILED

    def _save_edition(self, seq: int, view: str) -> str:
        """규정 화면에 적힌 지금 판 번호를 남기고 돌려준다. 못 찾으면 빈 글자."""
        found = re.search(rf"SEQ={seq}&(?:amp;)?SEQ_HISTORY=(\d+)", view)
        if found and self._editions is not None:
            self._editions.save_edition(seq, int(found[1]), self._today().isoformat())
        return found[1] if found else ""

    def _page(self, url: str, *, asset: bool = False) -> str | None:
        """화면에 보이는 글. 서버 차례가 아니면 None, 읽지 못했으면 빈 글자."""
        server = self._guard.server_group(url)
        if self._now() < self._resting.get(server, 0.0):
            return None
        if self._counter.used(f"rules:{server}", self._today().isoformat()) >= DAILY_CAP:
            return None
        if not self._gate.try_acquire(server, asset=asset)[0]:
            return None
        self._counter.take(f"rules:{server}", self._today().isoformat(), DAILY_CAP)
        res = self._fetch(url)
        if res.status != "ok":
            if res.reason in {"http_403", "http_429"}:
                self._gate.record_block(server, hard=True)
            else:
                self._rest(server)
            print(f"[rules] 읽지 못했다: {res.reason or res.status}", flush=True)
            return ""
        self._asked = server
        self._gate.record_success(server)
        return decode_html_bytes(res.content, res.content_type)

    def _law_page(self, seq: int) -> tuple[str, str] | None:
        """지금 시행하는 판의 `(주소, 글)`. 판 번호는 개정할 때마다 바뀐다."""
        view = self._page(_LAW_VIEW.format(seq=seq))
        if view is None:
            return None
        edition = self._save_edition(seq, view)
        if not edition:  # 화면 꼴이 바뀌었다. 같은 서버의 다른 규정도 마찬가지일 것이다
            self._rest(self._guard.server_group(_LAW_VIEW))
            return "", ""
        url = _LAW_TEXT.format(seq=seq, history=edition)
        return url, _visible(self._page(url, asset=True) or "")

    def _keep(self, key: str, title: str, url: str, text: str, today: str) -> None:
        if text:
            self._repo.save(RuleText(key, title, url, _redactor.redact(text), today))
        else:
            print(f"[rules] 원문에서 찾지 못했다: {key}", flush=True)
            self._repo.remove(key)

    def _keep_article(
        self, key: str, name: str, page: tuple[str, str], today: str, *needles: str
    ) -> None:
        url, text = page
        found = find_article(text, *needles)
        number, body = found or ("", "")
        self._keep(key, f"{name} {number}", url, body, today)

    def _read_law(self, today: str) -> str:
        page = self._law_page(21)
        if page is None or not page[1]:
            return WAIT if page is None else FAILED
        self._keep_article(LAW, "학칙", page, today, _RETAKE)
        self._keep_article(LAW_RESULT, "학칙", page, today, "재수강으로 취득한 성적")
        return DONE

    def _read_enroll(self, today: str) -> str:
        page = self._law_page(221)
        if page is None or not page[1]:
            return WAIT if page is None else FAILED
        self._keep_article(ENROLL, "수강신청 규정", page, today, _RETAKE)
        return DONE

    def _read_guide(self, today: str) -> str:
        html = self._page(_GUIDE_URL)
        if not html:
            return WAIT if html is None else FAILED
        self._keep(GUIDE, "성적평가 안내", _GUIDE_URL, find_guide(_visible(html)), today)
        return DONE

    def _read_office(self, today: str) -> str:
        html = self._page(_OFFICE_URL)
        if not html:
            return WAIT if html is None else FAILED
        found = find_office(_visible(html)) or ("", "")
        self._keep(OFFICE, found[0], _OFFICE_URL, found[1], today)
        return DONE

    def _download(self, url: str) -> StreamFetchResult:
        return stream_validated_url(
            url=url, guard=self._guard, politeness=None, user_agent=USER_AGENT
        )


def _visible(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(" ")
