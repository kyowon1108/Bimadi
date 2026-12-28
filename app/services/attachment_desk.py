"""공지의 첨부를 받아 읽는다. 처음 읽을 때와 다시 읽을 때가 같은 길을 쓴다."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from app.adapters.crawler.asset_reader import MAX_PREVIEW_CHARS
from app.adapters.crawler.url_guard import AllowlistedUrlGuard, UnsafeUrlError
from app.adapters.documents import DocumentReader, ReadState
from app.domain.attachment_order import CUT_NOTE, UNREAD_NOTE, telling_first
from app.domain.notice import READABLE_EXTS, AttachmentDeliveryMode, NoticeAttachment
from app.services._sync_support import PERMANENT_ASSET_FAILURES, StreamFetchResult

READER_EDITION = 3  # 첨부를 글로 바꾸는 방법이 달라지면 올린다. 앞 판으로 바꾼 글은 쓰지 않는다
MAX_FILES = 3
WHOLE = frozenset({ReadState.READ, ReadState.PICTURES})  # 끝까지 보았다
SKIPPED = "skipped"  # 읽을 수 있지만 몫을 넘어 열지 않았다

UNREAD = frozenset({ReadState.LOCKED, ReadState.BROKEN, ReadState.UNSUPPORTED, SKIPPED})

Fetch = Callable[[str, str], StreamFetchResult]  # (파일 주소, 그 파일이 걸린 쪽)


@dataclass(frozen=True, slots=True)
class FileText:
    """첨부 하나의 글. 이름이 같은 첨부가 있어 번호로 가린다."""

    id: str
    name: str
    text: str


@dataclass(slots=True)
class AttachmentsRead:
    files: list[FileText] = field(default_factory=list)
    pictures: list[tuple[str, bytes]] = field(default_factory=list)  # (파일 이름, 그림)
    states: dict[str, str] = field(default_factory=dict)
    is_complete: bool = True  # 다시 받아 볼 것이 없다
    is_put_off: bool = False  # 아직 물을 때가 아니다

    @property
    def texts(self) -> list[tuple[str, str]]:
        return [(f.name, f.text) for f in self.files]

    def told(self, attachments: Sequence[NoticeAttachment]) -> list[tuple[str, str]]:
        """AI에게 줄 (이름, 글). 못 읽은 파일은 못 읽었다고 말해, 거기서 확인하라고 적게 한다."""
        texts = {f.id: f.text for f in self.files}
        found: list[tuple[str, str]] = []
        for a in attachments:
            state, text = self.states.get(a.id, ""), texts.get(a.id, "")
            if state == ReadState.PARTLY and text:
                found.append((a.filename, f"{text}\n{CUT_NOTE}"))
            elif text:
                found.append((a.filename, text))
            elif state in UNREAD:
                found.append((a.filename, UNREAD_NOTE))
        return found

    def saw_all(self, attachments: Sequence[NoticeAttachment]) -> bool:
        """하나도 빠뜨리지 않고 읽었는가. 못 읽은 첨부에 마감이 적혀 있을 수 있다."""
        return all(self.states.get(a.id) in WHOLE for a in attachments)

    def marked(self, attachments: Sequence[NoticeAttachment]) -> tuple[NoticeAttachment, ...]:
        """첨부마다 읽은 상태와 앞부분을 적는다. 차례는 학교가 둔 그대로다."""
        texts = {f.id: f.text for f in self.files}
        return tuple(
            replace(
                a,
                read_state=self.states.get(a.id, a.read_state),
                extracted_preview=texts.get(a.id, a.extracted_preview)[:MAX_PREVIEW_CHARS],
            )
            for a in attachments
        )


class AttachmentDesk:
    def __init__(self, reader: DocumentReader, guard: AllowlistedUrlGuard, fetch: Fetch) -> None:
        self._reader, self._guard, self._fetch = reader, guard, fetch

    def chosen(self, attachments: Sequence[NoticeAttachment]) -> list[NoticeAttachment]:
        """열어 볼 것. 요강과 공고가 먼저고 빈 양식은 나중이다."""
        return [a for a in telling_first(attachments) if self._can_open(a)][:MAX_FILES]

    def _can_open(self, a: NoticeAttachment) -> bool:
        if (
            a.is_roster_excluded
            or a.delivery_mode != AttachmentDeliveryMode.DIRECT_REDIRECT
            or a.file_ext.lower() not in READABLE_EXTS
        ):
            return False
        try:
            self._guard.validate(a.source_url, asset=True)
        except (UnsafeUrlError, ValueError):
            return False
        return True

    def read(self, attachments: Sequence[NoticeAttachment]) -> AttachmentsRead:
        chosen, found = self.chosen(attachments), AttachmentsRead()
        for a in attachments:
            if a not in chosen and self._can_open(a):
                found.states[a.id] = SKIPPED
        for a in chosen:
            answer = self._fetch(a.source_url, a.page_url)
            if answer.status == "politeness":
                return AttachmentsRead(is_complete=False, is_put_off=True)
            if answer.status != "ok":
                found.states[a.id] = ReadState.BROKEN.value
                found.is_complete &= answer.reason in PERMANENT_ASSET_FAILURES
                continue
            data, answer.content = answer.content, b""
            seen = self._reader.read(a.filename, data, a.file_ext)
            found.states[a.id] = seen.state.value
            # 빈 파일이나 안내 쪽이 `성공`으로 온다. 읽은 것으로 치지 않고 다시 받아 본다
            if not data or data.lstrip()[:1] == b"<":
                found.is_complete = False
            if seen.text:
                found.files.append(FileText(a.id, a.filename, seen.text))
            found.pictures.extend((a.filename, picture) for picture in seen.pictures)
        return found
