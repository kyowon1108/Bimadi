"""Claude로 공지에서 마감, 금액, 자격을 뽑는다. 못 읽으면 규칙 분석으로 대신한다."""

from __future__ import annotations

import base64
import copy
import json
import re
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol
from zoneinfo import ZoneInfo

from app.adapters.ai.condition_reader import ConditionReader
from app.adapters.ai.grounding import (
    GroundingValidator,
    benefit_appears_in_text,
    quote_appears_in_text,
)
from app.adapters.ai.image_prep import MAX_TILES, split_poster
from app.adapters.ai.reading_prompt import (
    AGAIN,
    FILL_EVERY_SLOT,
    RECHECK,
    SCHEMA,
    SECOND_SCHEMA,
    SYSTEM,
    notice_block,
)
from app.adapters.ai.ready_readings import (
    Fixes,
    NoReadyAnswerError,
    ReadyReading,
    ReadyReadings,
)
from app.adapters.ai.redactor import PiiRedactor
from app.adapters.ai.rule_analyzer import RuleBasedNoticeAnalyzer
from app.adapters.ai.second_look import SecondLook
from app.config import AI_BACKFILL_UNTIL, AI_SECOND_LOOK, AppConfig
from app.domain.apply_link import written_apply_link
from app.domain.attachment_order import CUT_NOTE
from app.domain.card_line import cut_at_sentence
from app.domain.deadline_label import distinct_labels, settle_steps
from app.domain.earlier_reading import EarlierReading
from app.domain.notice import (
    DeadlineKind,
    DeadlineSpec,
    NoticePurpose,
)
from app.domain.plain_words import undot
from app.domain.written_facts import unwritten_facts
from app.ports.gateways import AnalysisResult, NoticeAIAnalyzer

if TYPE_CHECKING:
    from anthropic import Anthropic

KST = ZoneInfo("Asia/Seoul")
SUMMARY_LIMIT = 200


_MONEY = re.compile(
    r"\d\s*(?:[만천억]|백만|천만)?\s*(?:원|엔|위안|달러|유로|%|[A-Z]{3})|[$€¥£]\s*\d"
    r"|\b(?:USD|EUR|JPY|CNY)\s*\d|\d\s*(?:[만억]|백만|천만)|등록금|학비|수업료|입학금|기숙사|전액"
)
_IDLE_ASIDE = re.compile(r"\s*\((?![^)]*(?:\d|일부|반액|절반|한도))[^)]*\)")
_SMALL_MONEY = re.compile(r"교통비|식비|실비|탐방|여비|상품권")


def money_only(benefit: str) -> str:
    """`등록금 전액 + 월 50만원`에서 돈이 아닌 것과 실비를 빼고, 카드 한 줄에 들 만큼만 남긴다."""
    # `등록금 전액(최대 350만원)`, `등록금(일부)`의 괄호는 금액을 줄이는 말이라 남긴다
    parts = [_IDLE_ASIDE.sub("", part).strip() for part in benefit.split("+")]
    kept = [part for part in parts if _MONEY.search(part) and not _SMALL_MONEY.search(part)][:3]
    while len(kept) > 1 and len(" + ".join(kept)) > 34:
        kept.pop()
    line = " + ".join(kept)
    if len(line) > 60:  # 글자 중간에서 자르면 괄호가 열린 채 남는다
        line = _ASIDE.sub("", line).strip()
    return line if len(line) <= 60 else cut_at_word(line, 60)


_ASIDE = re.compile(r"\s*\([^()]*\)")


def cut_at_word(text: str, limit: int) -> str:
    return text[: limit + 1].rsplit(" ", 1)[0].rstrip(" ,·(")


def _to_analysis_result(
    payload: dict,
    validator: GroundingValidator,
    source_text: str,
    *,
    saw_images: bool = False,
) -> AnalysisResult:
    if not payload.get("is_spam") and not ("deadlines" in payload and payload.get("summary")):
        raise ValueError("빈 답")  # 답이 비었는데 마감이 없다고 읽으면 안 된다
    try:
        purpose = NoticePurpose(str(payload.get("purpose", "academic")).strip())
    except ValueError:
        purpose = NoticePurpose.ACADEMIC

    raw_deadlines: list[DeadlineSpec] = []
    zones: list[str] = []
    for item in payload.get("deadlines", []) or []:
        if not isinstance(item, dict) or not item.get("ends_at"):
            continue
        try:
            kind = DeadlineKind(str(item.get("kind", "event")))
        except ValueError:
            kind = DeadlineKind.EVENT
        zones.append(str(item.get("time_zone") or ""))
        raw_deadlines.append(
            DeadlineSpec(
                label=undot(" ".join(str(item.get("label") or "").split()))[:60],
                kind=kind,
                starts_at=str(item["starts_at"]) if item.get("starts_at") else None,
                ends_at=str(item["ends_at"]),
                is_dept_priority=bool(item.get("is_dept_priority", False)),
                evidence_quote=str(item.get("evidence_quote") or "")[:180],
                from_image=item.get("source") == "image",
            )
        )
    names = distinct_labels([d.label for d in raw_deadlines], [d.kind for d in raw_deadlines])
    raw_deadlines = [replace(d, label=n) for d, n in zip(raw_deadlines, names, strict=True)]
    validated = validator.validate(
        tuple(raw_deadlines), source_text, demote_unlabelled=False, zones=zones
    )
    validated = settle_steps(validated, str(payload.get("apply_method") or ""))
    # 원문에 없는 금액은 비운다. 포스터를 함께 보았으면 글자로 견줄 수 없다
    benefit = money_only(str(payload.get("benefit_text") or ""))
    if not saw_images and not benefit_appears_in_text(benefit, source_text):
        benefit = ""
    return AnalysisResult(
        purpose=purpose,
        summary=cut_at_sentence(str(payload.get("summary") or ""), SUMMARY_LIMIT),
        benefit_text=benefit,
        apply_method=str(payload.get("apply_method") or "")[:120],
        apply_url=written_apply_link(
            str(payload.get("apply_url") or ""),
            str(payload.get("apply_method") or ""),
            source_text,
            saw_images=saw_images,
        ),
        eligibility=ConditionReader(source_text, saw_images).read(payload),
        deadlines=validated,
        confidence=0.88 if validated else 0.65,
        source="anthropic",
        is_spam=bool(payload.get("is_spam", False)),
    )


def _unfit_fix(answer: dict, source: str) -> str:
    """검수 없이 들어오는 고침에서만 더 보는 것. 쓸 수 있으면 빈 글자다."""
    if answer.get("is_spam"):  # 숨긴 공지는 고침을 지워도 돌아오지 않는다
        return "공지를 숨기는 고침은 넣지 않습니다."
    shown = f"{answer.get('summary') or ''}\n{answer.get('apply_method') or ''}"
    if missing := unwritten_facts(shown, source):
        return f"요약이나 신청 방법에 원문에 없는 것이 있습니다: {', '.join(missing)}"
    return ""


_WRITTEN_BY_AI = {
    "quote",
    "text",
    "name",
    "benefit_text",
    "open_to",
    "evidence_quote",
    "replaces",
}


def _text(text: str) -> dict:
    return {"type": "text", "text": text}


def _image_block(jpeg: bytes) -> dict:
    data = base64.standard_b64encode(jpeg).decode("ascii")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": data},
    }


MISFIT_LIMIT = 10  # 미리 읽은 답이 이보다 많이 어긋나면 우리가 틀렸다. AI를 부르지 않는다


class StaleReadingError(RuntimeError):
    """원문은 그대로인데 미리 읽은 답이 대조를 통과하지 못한다."""


class UnusableAnswerError(RuntimeError):
    """모델이 끝까지 답하지 못했다. 답을 쓰지 않는다."""


class _LateClaude:
    """AI를 처음 부를 때 `anthropic`을 불러온다. 불러오는 데 서버를 켜는 시간의 반이 든다."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._lock = threading.Lock()
        self._real: Anthropic | None = None

    @property
    def beta(self) -> Any:
        with self._lock:
            if self._real is None:
                from anthropic import Anthropic

                self._real = Anthropic(api_key=self._api_key, timeout=180.0, max_retries=2)
            return self._real.beta


class AnthropicNoticeAnalyzer(NoticeAIAnalyzer):
    """Claude로 본문, 첨부, 포스터 이미지를 함께 읽는다."""

    body_limit = 40_000
    attachment_limit = 20_000

    def __init__(
        self,
        api_key: str,
        redactor: PiiRedactor,
        validator: GroundingValidator,
        *,
        model: str = "claude-sonnet-5-6",
        client: Anthropic | None = None,
    ) -> None:
        self._redactor = redactor
        self._validator = validator
        self._model = model
        self._client: Anthropic | _LateClaude = client or _LateClaude(api_key)

    def _within_limit(self, text: str) -> str:
        """길면 자르고 잘랐다고 적는다. 적은 말까지 잘리면 AI가 뒤가 더 있는 줄 모른다."""
        if len(text) <= self.attachment_limit:
            return text
        return f"{text[: self.attachment_limit - len(CUT_NOTE) - 1]}\n{CUT_NOTE}"

    def _build_user_prompt(
        self,
        title: str,
        body_text: str,
        board_label: str,
        department: str,
        posted_at: str,
        attachments: list[tuple[str, str]],
    ) -> tuple[str, str]:
        """(AI에게 보내는 공지, 답과 견줄 원문)."""
        safe_body = self._redactor.redact(body_text)[: self.body_limit]
        files = [
            (self._redactor.redact(name), self._within_limit(self._redactor.redact(text)))
            for name, text in attachments
        ]
        title = self._redactor.redact(title)
        att_text = "\n".join(f"[{name}] {text}" for name, text in files)
        prompt = notice_block(
            title=title,
            board=board_label,
            department=department,
            posted_at=posted_at,
            body=safe_body,
            attachments=files,
        )
        return prompt, f"{title}\n{safe_body}\n{att_text}"

    def analyze(
        self,
        *,
        title,
        body_text,
        board_label,
        department,
        posted_at,
        attachment_texts=None,
        images=None,
        earlier: EarlierReading | None = None,
        may_ask_again: Callable[[], bool] = lambda: False,
    ):
        """한 번 읽고, 중요한 것이 빠졌으면 빠진 것만 한 번 더 묻는다."""
        prompt, grounding_text = self._build_user_prompt(
            title, body_text, board_label, department, posted_at, attachment_texts or []
        )
        tiles, saw_every_image = 0, True
        content: list[dict] = []
        for number, (name, data) in enumerate(images or [], start=1):
            room = MAX_TILES - tiles
            cut = split_poster(data, room + 1)
            parts = cut[:room]
            saw_every_image &= bool(parts) and len(cut) <= room
            if not parts:
                continue
            tiles += len(parts)
            # 공지 그림은 앞에 `image/png`처럼 종류가, 첨부에서 그린 쪽은 파일 이름이 온다
            page_of = "" if name.startswith("image/") else self._redactor.redact(name)
            of = f" (첨부 `{page_of}`의 쪽)" if page_of else ""
            content.append({"type": "text", "text": f"이미지 {number}{of}"})
            content.extend(_image_block(part) for part in parts)
        checklist = self._redactor.redact(earlier.numbered()) if earlier else ""
        asked = [prompt, f"{AGAIN}\n{checklist}" if checklist else "", FILL_EVERY_SLOT]
        payload = self._ask([*content, _text("\n\n".join(filter(None, asked)))], SCHEMA)

        def settle(answer: dict, before: EarlierReading | None = None) -> AnalysisResult:
            result = self._settle(answer, grounding_text, images or [], bool(tiles), before)
            return replace(result, saw_every_image=saw_every_image)

        first = settle(payload, earlier)
        look = SecondLook(payload, first, grounding_text)
        if first.is_spam or not look.is_needed or not may_ask_again():
            return first
        try:
            question = f"{prompt}\n\n{look.question()}\n\n{RECHECK}"
            second = self._ask([*content, _text(question)], SECOND_SCHEMA)
            self._redact_facts(second)
            result = settle(look.merged(second, settle), earlier)
        except Exception as exc:  # 첫 답은 이미 원문과 견줬다. 두 번째가 잘못돼도 버리지 않는다
            print(f"다시 묻지 못했다: {type(exc).__name__}", file=sys.stderr, flush=True)
            return first
        who = replace(result.eligibility, unanswered=look.unanswered(second))
        return replace(result, eligibility=who)

    def _ask(self, content: list[dict], schema: dict) -> dict:
        response = self._client.beta.messages.create(
            model=self._model,
            max_tokens=16_000,  # 사실이 많은 공지는 생각까지 6천 토큰을 넘는다
            system=SYSTEM,
            messages=[{"role": "user", "content": content}],
            output_config={
                "effort": "medium",
                "format": {"type": "json_schema", "schema": schema},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason != "end_turn":
            raise UnusableAnswerError(str(response.stop_reason))
        text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
        if not text:
            raise UnusableAnswerError("empty")
        return json.loads(text)

    def settle_ready(
        self,
        ready: ReadyReading,
        *,
        title: str,
        body_text: str,
        board_label: str,
        posted_at: str,
        attachment_texts: list[tuple[str, str]] | None = None,
        images: list[tuple[str, bytes]] | None = None,
        **_: object,
    ) -> AnalysisResult:
        """미리 읽어 둔 답도 지금의 원문과 똑같이 견준다."""
        _, source = self._build_user_prompt(
            title, body_text, board_label, "", posted_at, attachment_texts or []
        )
        if ready.by == "fix":
            if why := _unfit_fix(ready.answer, source):
                raise StaleReadingError(why)
            told = ready.answer  # 통과해야 할 수를 답에서 직접 센다. 적어 온 수를 믿지 않는다
            ready = replace(
                ready,
                days=len(told["deadlines"]),
                rules=len(told["conditions"]),
                duties=len(told["duties"]),
                pays=bool(money_only(told["benefit_text"])),
            )
        answer = copy.deepcopy(ready.answer)  # 확인하면서 가리고 고치므로 원본은 두고 쓴다
        result = self._settle(answer, source, images or [], bool(images), None)
        rules, duties = len(result.eligibility.conditions), len(result.eligibility.duties)
        if not ready.still_fits(len(result.deadlines), rules):
            missing = ready.missing(len(result.deadlines), rules)
            raise StaleReadingError(f"원문에서 찾지 못한 값이 있습니다: {missing}개")
        whole = ready.is_whole(rules, duties, bool(result.benefit_text))
        return replace(result, checked=whole, read_by=ready.by, answer_id=ready.id)

    def _settle(
        self,
        payload: dict,
        grounding_text: str,
        images: list[tuple[str, bytes]],
        saw_images: bool,
        earlier: EarlierReading | None,
    ) -> AnalysisResult:
        if not saw_images:  # 보내지 않은 포스터에서 읽었다는 날짜는 근거 검사를 그대로 받는다
            for key in ("conditions", "details", "duties", "deadlines", "glance"):
                for item in payload.get(key, ()):
                    item["source"] = "body"
        for key in ("summary", "benefit_text", "apply_method", "eligibility_summary"):
            payload[key] = self._redactor.redact(payload[key])
        self._redact_facts(payload)
        result = _to_analysis_result(
            payload,
            self._validator,
            grounding_text,
            saw_images=saw_images,
        )
        if earlier:
            reasons = {item["number"]: item["why"] for item in payload.get("left_out") or ()}
            who = earlier.kept_in(
                result.eligibility, reasons, lambda q: quote_appears_in_text(q, grounding_text)
            )
            result = replace(result, eligibility=who)
        number = payload["poster_number"]
        chosen = number - 1 if saw_images and 1 <= number <= len(images) else -1
        topics = tuple(dict.fromkeys(t.strip()[:20] for t in payload["topics"] if t.strip()))
        return replace(result, poster_index=chosen, topics=topics[:8])

    def _redact_facts(self, payload: dict) -> None:
        """자르기 전에 가린다. 잘린 연락처는 알아보지 못한다."""
        for part in ("programs", "conditions", "details", "duties", "deadlines", "glance"):
            for item in payload.get(part, ()):
                for key in _WRITTEN_BY_AI & item.keys():
                    item[key] = self._redactor.redact(item[key])


class DailyCounter(Protocol):
    def take(self, name: str, day: str, cap: int) -> bool:
        """오늘 쓴 수가 cap보다 적으면 하나 더하고 True를 준다."""

    def used(self, name: str, day: str) -> int: ...


class BudgetedNoticeAnalyzer(NoticeAIAnalyzer):
    """하루 한도 안에서 Claude에게 묻고, 못 쓰면 규칙으로 분석한다."""

    def __init__(
        self,
        config: AppConfig,
        counter: DailyCounter | None = None,
        ready: ReadyReadings | None = None,
        fixes: Fixes | None = None,
        is_paused: Callable[[], bool] = lambda: False,
    ) -> None:
        """`is_paused`가 참이면 오늘 한도를 다 쓴 것처럼 묻지 않는다. 쓴 횟수는 그대로다."""
        self._counter = counter
        self._is_paused = is_paused
        self._usual_cap = config.ai_daily_call_cap
        self._backfill_cap = config.ai_backfill_cap
        self._lock = threading.Lock()
        self._day = ""
        self._calls = 0
        self._redactor = PiiRedactor()
        self._validator = GroundingValidator()
        self._rule = RuleBasedNoticeAnalyzer(self._validator)
        self._ready = ready or ReadyReadings(fixes=fixes)
        self._misfits = 0
        self._claude = (
            AnthropicNoticeAnalyzer(
                config.anthropic_api_key,
                self._redactor,
                self._validator,
                model=config.anthropic_model,
            )
            if config.anthropic_api_key
            else None
        )

    @property
    def ai_enabled(self) -> bool:
        return self._claude is not None

    @property
    def backfilling(self) -> bool:
        """밀린 공지를 몰아서 읽는 기간인가."""
        return self._backfill_cap > 0 and datetime.now(KST).date() <= AI_BACKFILL_UNTIL

    @property
    def _daily_cap(self) -> int:
        return max(self._usual_cap, self._backfill_cap) if self.backfilling else self._usual_cap

    @property
    def has_budget(self) -> bool:
        """오늘 AI에게 더 물을 수 있는가."""
        if self._is_paused():
            return False
        today = datetime.now(KST).strftime("%Y-%m-%d")
        if self._counter is not None:
            return self._counter.used("ai_calls", today) < self._daily_cap
        return self._day != today or self._calls < self._daily_cap

    def _consume_budget(self) -> bool:
        if self._is_paused():
            return False
        today = datetime.now(KST).strftime("%Y-%m-%d")
        if self._counter is not None:
            return self._counter.take("ai_calls", today, self._daily_cap)
        with self._lock:
            if self._day != today:
                self._day = today
                self._calls = 0
            if self._calls >= self._daily_cap:
                return False
            self._calls += 1
            return True

    def _may_ask_again(self) -> bool:
        return AI_SECOND_LOOK and self._consume_budget()

    def has_ready(self, title: str, posted_at: str, mark: str) -> bool:
        return self._ready.find(title, posted_at, mark) is not None

    @property
    def ready_edition(self) -> str:
        return self._ready.edition

    @property
    def budget_left(self) -> int:
        """오늘 AI에게 더 물을 수 있는 횟수."""
        if self._is_paused():
            return 0
        today = datetime.now(KST).strftime("%Y-%m-%d")
        used = self._counter.used("ai_calls", today) if self._counter else self._calls
        return max(0, self._daily_cap - used) if self.ai_enabled else 0

    def seed_for(self, title: str, posted_at: str, mark: str) -> bool:
        """배포에 든 답이 이 공지에 맞는가."""
        found = self._ready.find(title, posted_at, mark)
        return found is not None and found.by == "seed"

    def try_fix(self, fix: ReadyReading, **asked) -> tuple[AnalysisResult | None, str]:
        """(지금의 원문에 이 고침을 넣은 값, 쓸 수 없는 까닭). 둘 가운데 하나만 있다."""
        try:
            return self._checker.settle_ready(fix, **asked), ""
        except StaleReadingError as exc:
            return None, str(exc)
        except (KeyError, ValueError, TypeError, AttributeError):
            return None, "답의 모양이 다릅니다."

    @property
    def _checker(self) -> AnthropicNoticeAnalyzer:
        """원문과 견주는 일에는 AI의 열쇠가 필요 없다."""
        return self._claude or AnthropicNoticeAnalyzer("", self._redactor, self._validator)

    def _from_ready(self, answer: ReadyReading, kwargs: dict) -> AnalysisResult | None:
        if self._claude is None and answer.by != "fix":
            return None
        try:
            return self._checker.settle_ready(answer, **kwargs)
        except (StaleReadingError, KeyError, ValueError, TypeError, AttributeError) as exc:
            self._misfits += 1
            print(f"미리 읽은 답을 쓰지 못했다: {type(exc).__name__}", flush=True)
            return None

    def analyze(self, **kwargs) -> AnalysisResult:
        """`only_ready`면 미리 읽은 답만 쓴다. 쓸 것이 없으면 NoReadyAnswerError."""
        known = kwargs["title"], kwargs["posted_at"], kwargs.pop("mark", "")
        only_ready = kwargs.pop("only_ready", False)
        refused = "", ""
        answer = self._ready.find(*known)
        while (
            answer is not None and answer.by == "fix" and (why := self.try_fix(answer, **kwargs)[1])
        ):
            refused = answer.id, why
            self._ready.refuse(answer, why)
            answer = self._ready.find(*known)
        if answer is not None:
            if ready := self._from_ready(answer, kwargs):
                return ready
            if self._misfits > MISFIT_LIMIT:
                return self._rule.analyze(**kwargs)  # 규칙으로 읽으면 저장된 옛 값이 남는다
        if only_ready:
            raise NoReadyAnswerError(*refused)
        if self._claude is not None and self._consume_budget():
            try:
                return self._claude.analyze(**kwargs, may_ask_again=self._may_ask_again)
            except Exception as exc:
                print(f"AI 분석 실패: {type(exc).__name__}", file=sys.stderr, flush=True)
        return self._rule.analyze(**kwargs)
