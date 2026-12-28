"""옛 주소에서 쓰던 로그인과 찜을 새 주소로 옮긴다. 쿠키는 주소마다 따로라 그냥 넘기면 잃는다."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass

from app.adapters.auth.kakao_oauth import SessionTokenCodec
from app.domain.student import StudentProfile
from app.ports.repositories import StudentRepository
from app.services.campus_services import AuthService

TICKET_SECONDS = 120
_TICKET = "move:"
_PROOF = "moved:"


@dataclass(frozen=True, slots=True)
class Arrival:
    """새 주소에 들어온 사람과, 옛 주소의 로그인을 지워도 된다는 증서."""

    who: StudentProfile
    proof: str


class AddressMove:
    """옮기는 표는 한 번만, 2분 안에만 쓴다. 로그인 쿠키와 서로 바꿔 쓸 수 없다."""

    def __init__(
        self, codec: SessionTokenCodec, students: StudentRepository, auth: AuthService
    ) -> None:
        self._codec = codec
        self._students = students
        self._auth = auth
        self._used: dict[str, float] = {}
        self._lock = threading.Lock()

    def ticket_for(self, profile: StudentProfile) -> str:
        return self._codec.sign(f"{_TICKET}{secrets.token_hex(8)}:{profile.id}", TICKET_SECONDS)

    def arrive(self, ticket: str, here: StudentProfile | None) -> Arrival | None:
        """표의 주인으로 새 주소에 들어온다. 새 주소에서 이미 쓰고 있었으면 둘을 합친다."""
        said = self._codec.verify(ticket) or ""
        if not said.startswith(_TICKET) or not self._first_time(said):
            return None
        old = self._students.get_by_id(said.removeprefix(_TICKET).partition(":")[2])
        if old is None:
            return None
        proof = self._codec.sign(f"{_PROOF}{old.id}", TICKET_SECONDS)
        return Arrival(self._auth.join_two(old, here), proof)

    def may_forget(self, proof: str, session: str | None) -> bool:
        """이 로그인이 새 주소로 무사히 옮겨졌는가. 아니면 지우지 않는다."""
        owner = self._codec.verify(session)
        return bool(owner) and self._codec.verify(proof) == f"{_PROOF}{owner}"

    def _first_time(self, said: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._used = {k: until for k, until in self._used.items() if until > now}
            if said in self._used:
                return False
            self._used[said] = now + TICKET_SECONDS + 5
            return True
