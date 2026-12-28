"""광운대 단과대·학과 카탈로그 및 예약 주소."""

from __future__ import annotations

from app.domain.campus import BookingLink
from app.domain.notice import NoticePurpose

PURPOSE_OPTIONS: list[dict[str, str]] = [
    {"id": p.value, "label": p.label} for p in NoticePurpose if p != NoticePurpose.LIFE
] + [{"id": NoticePurpose.LIFE.value, "label": NoticePurpose.LIFE.label}]

# 질문의 학교생활 묶음에서 바로 여는 예약 화면. 시간과 자리는 바뀌므로 적어 두지 않는다
BOOKING_LINKS: tuple[BookingLink, ...] = (
    BookingLink("스터디룸 예약", "https://kupis.kw.ac.kr/"),
    BookingLink("열람실 좌석", "https://kupis.kw.ac.kr/"),
    BookingLink("진로, 취업 상담 예약", "https://job.kw.ac.kr/jobprogram/counsel.php"),
)
