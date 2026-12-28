"""시험 전용 예시 공지·식단·학사일정 데이터."""

from __future__ import annotations

from app.domain.campus import AcademicEvent, DailyCafeteriaMenu, MealCorner
from app.domain.notice import (
    AttachmentDeliveryMode,
    DeadlineKind,
    DeadlineSpec,
    EligibilityCriteria,
    MergedSourceRef,
    Notice,
    NoticeAttachment,
    NoticePurpose,
)


def build_sample_notices(*, is_sample: bool = False) -> list[Notice]:
    """시험에서 직접 저장소에 넣어 쓰는 예시 공지 목록."""
    source = "seed" if is_sample else "rule"
    return [
        Notice(
            id="seed-53853",
            source_board="kw-notice",
            board_label="광운대 메인 공지 [학사]",
            department="학사지원팀",
            college="",
            title="2027학년도 1학기 휴학 일정 및 절차 안내",
            summary=(
                "창업·일반·군입대 휴학 유형별로 신청 마감이 다르므로 본인 유형의 마감을 확인하세요."
            ),
            body_text=(
                "2027학년도 1학기 휴학 신청 일정을 안내합니다.\n"
                "- 창업휴학: 2027년 1월 22일(금)까지 창업지원단 경유 제출\n"
                "- 일반휴학: 2027년 2월 10일(수) ~ 2027년 2월 26일(금) KLAS 온라인 신청\n"
                "- 군입휴학(인터넷): 2027년 3월 22일(월)까지 신청\n"
                "- 군입휴학(방문): 2027년 6월 7일(월)까지 학사지원팀 제출\n"
                "등록금 납부 전 일반휴학은 2월 26일 마감을 반드시 지켜야 합니다."
            ),
            source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853",
            posted_at="2026-12-20",
            updated_at="2026-12-23",
            purpose=NoticePurpose.ACADEMIC,
            benefit_text="등록금 이월 가능",
            apply_method="KLAS 로그인 → 학적 → 휴학신청",
            apply_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853",
            eligibility=EligibilityCriteria(
                grades=(1, 2, 3, 4),
                undergrad_only=True,
                summary_text="학부 재학생 전체 (신입생 첫 학기 일반휴학 제한)",
            ),
            deadlines=(
                DeadlineSpec(
                    label="창업휴학 신청",
                    kind=DeadlineKind.APPLY,
                    ends_at="2027-01-22T17:00",
                    evidence_quote="창업휴학: 2027년 1월 22일(금)까지 창업지원단 경유 제출",
                ),
                DeadlineSpec(
                    label="일반휴학 신청",
                    kind=DeadlineKind.APPLY,
                    starts_at="2027-02-10",
                    ends_at="2027-02-26T17:00",
                    is_dept_priority=True,
                    evidence_quote=(
                        "일반휴학: 2027년 2월 10일(수) ~ 2027년 2월 26일(금) KLAS 온라인 신청"
                    ),
                ),
                DeadlineSpec(
                    label="군입휴학 (인터넷)",
                    kind=DeadlineKind.APPLY,
                    ends_at="2027-03-22T17:00",
                    evidence_quote="군입휴학(인터넷): 2027년 3월 22일(월)까지 신청",
                ),
                DeadlineSpec(
                    label="군입휴학 (방문)",
                    kind=DeadlineKind.DOCUMENT,
                    ends_at="2027-06-07T17:00",
                    evidence_quote="군입휴학(방문): 2027년 6월 7일(월)까지 학사지원팀 제출",
                ),
            ),
            attachments=(
                NoticeAttachment(
                    id="att-seed-1",
                    filename="2027-1_휴학신청_절차안내.pdf",
                    file_ext="pdf",
                    source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853",
                    page_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853",
                    delivery_mode=AttachmentDeliveryMode.SOURCE_PAGE_SESSION,
                    extracted_preview=(
                        "일반휴학은 보호자 동의 및 도서 미납 확인 후 최종 승인됩니다."
                    ),
                ),
            ),
            confidence=0.96,
            is_pinned=True,
            is_sample=is_sample,
            analysis_source=source,
            detail_fetched=True,
        ),
        Notice(
            id="seed-unhae-2027",
            source_board="dept-aicon",
            board_label="인공지능융합대학 공지",
            department="소프트웨어학부",
            college="인공지능융합대학",
            title="[장학] 2027년 운해장학금 신규 장학생 추천 안내 (학과 제출 우선)",
            summary=(
                "재단 접수일보다 소속 학과 사무실 추천서 마감일이 빠르므로 "
                "12월 29일 마감을 먼저 챙기세요."
            ),
            body_text=(
                "운해장학재단 2027학년도 신규 장학생을 선발합니다.\n"
                "- 지원 금액: 연간 800만원 (등록금 및 학업장려금)\n"
                "- 소프트웨어학부 학과 서류 제출 마감: 2026년 12월 29일(화) 15:00\n"
                "- 재단 최종 온라인 접수 마감: 2027년 1월 5일(화) 18:00\n"
                "- 최종 합격자 발표: 2027년 1월 28일(목)\n"
                "직전 학기 3.5 이상, 2~3학년 재학생 지원 가능."
            ),
            source_url="https://aicon.kw.ac.kr/main/main.php",
            posted_at="2026-12-22",
            updated_at="2026-12-22",
            purpose=NoticePurpose.MONEY,
            benefit_text="연간 800만원",
            apply_method="학과사무실 서류 방문 제출 후 재단 온라인 접수",
            apply_url="https://aicon.kw.ac.kr/main/main.php",
            eligibility=EligibilityCriteria(
                grades=(2, 3),
                colleges=("인공지능융합대학",),
                undergrad_only=True,
                summary_text="학부 2~3학년 재학생, 직전 학기 평점 3.5 이상",
            ),
            deadlines=(
                DeadlineSpec(
                    label="학과 사무실 서류 제출",
                    kind=DeadlineKind.DOCUMENT,
                    ends_at="2026-12-29T15:00",
                    is_dept_priority=True,
                    evidence_quote="소프트웨어학부 학과 서류 제출 마감: 2026년 12월 29일(화) 15:00",
                ),
                DeadlineSpec(
                    label="재단 최종 온라인 접수",
                    kind=DeadlineKind.APPLY,
                    ends_at="2027-01-05T18:00",
                    evidence_quote="재단 최종 온라인 접수 마감: 2027년 1월 5일(화) 18:00",
                ),
                DeadlineSpec(
                    label="최종 합격자 발표",
                    kind=DeadlineKind.RESULT,
                    ends_at="2027-01-28",
                    evidence_quote="최종 합격자 발표: 2027년 1월 28일(목)",
                ),
            ),
            merged_sources=(
                MergedSourceRef(
                    notice_id="seed-unhae-main",
                    board_label="광운대 메인 공지 [등록/장학]",
                    title="[장학] 2027년 운해장학금 신규 장학생 안내",
                    source_url="https://www.kw.ac.kr/ko/life/notice.jsp",
                    posted_at="2026-12-21",
                ),
            ),
            confidence=0.95,
            is_sample=is_sample,
            analysis_source=source,
            detail_fetched=True,
        ),
        Notice(
            id="seed-sugang-2027",
            source_board="kw-notice",
            board_label="광운대 메인 공지 [학사]",
            department="교육지원팀",
            college="",
            title="2027학년도 1학기 수강신청 일정 공고",
            summary=(
                "다전공 신청(2/10~12)과 2~4학년 수강신청(2/18~19) 날짜를 한 번에 달력에 담아두세요."
            ),
            body_text=(
                "2027학년도 1학기 수강신청 및 다전공 일정을 안내합니다.\n"
                "- 다전공/부전공 신청: 2027년 2월 10일(수) ~ 2월 12일(금)\n"
                "- 2~4학년 본 수강신청: 2027년 2월 18일(목) ~ 2월 19일(금)\n"
                "- 등록금 본 납부 기간: 2027년 2월 15일(월) ~ 2월 26일(금)"
            ),
            source_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53891",
            posted_at="2026-12-23",
            updated_at="2026-12-23",
            purpose=NoticePurpose.ACADEMIC,
            benefit_text="",
            apply_method="광운대 수강신청 전용 웹페이지",
            apply_url="https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53891",
            eligibility=EligibilityCriteria(
                grades=(1, 2, 3, 4),
                undergrad_only=True,
                summary_text="학부 재학생 및 복학 예정자",
            ),
            deadlines=(
                DeadlineSpec(
                    label="다전공·부전공 신청",
                    kind=DeadlineKind.APPLY,
                    starts_at="2027-02-10",
                    ends_at="2027-02-12T17:00",
                    evidence_quote="다전공/부전공 신청: 2027년 2월 10일(수) ~ 2월 12일(금)",
                ),
                DeadlineSpec(
                    label="2~4학년 본 수강신청",
                    kind=DeadlineKind.APPLY,
                    starts_at="2027-02-18",
                    ends_at="2027-02-19T17:00",
                    evidence_quote="2~4학년 본 수강신청: 2027년 2월 18일(목) ~ 2월 19일(금)",
                ),
                DeadlineSpec(
                    label="등록금 본 납부 기간",
                    kind=DeadlineKind.EVENT,
                    starts_at="2027-02-15",
                    ends_at="2027-02-26",
                    evidence_quote="등록금 본 납부 기간: 2027년 2월 15일(월) ~ 2월 26일(금)",
                ),
            ),
            confidence=0.94,
            is_pinned=True,
            is_sample=is_sample,
            analysis_source=source,
            detail_fetched=True,
        ),
        Notice(
            id="seed-hackathon-2027",
            source_board="dept-inno",
            board_label="대학혁신사업단",
            department="대학혁신사업단",
            college="",
            title="겨울방학 AI·SW 캠퍼스 아이디어 해커톤 참가팀 모집",
            summary="총상금 450만원 규모. 2~4인 팀 단위 모집이며 12월 27일 자정 마감됩니다.",
            body_text=(
                "광운대 재학생 대상 겨울방학 AI·SW 해커톤 참가팀을 모집합니다.\n"
                "- 총상금: 450만원 (대상 200만원) 및 수료 마일리지 지급\n"
                "- 신청 마감: 2026년 12월 27일(일) 23:59\n"
                "- 본 행사: 2027년 1월 14일(목) ~ 1월 15일(금) 기념관"
            ),
            source_url="https://inno.kw.ac.kr/bulletin/notice.php",
            posted_at="2026-12-21",
            updated_at="2026-12-21",
            purpose=NoticePurpose.EXPERIENCE,
            benefit_text="총상금 450만원 · 팀 2~4인",
            apply_method="비교과 통합시스템(온라인) 팀장 대표 접수",
            apply_url="https://inno.kw.ac.kr/bulletin/notice.php",
            eligibility=EligibilityCriteria(
                grades=(1, 2, 3, 4),
                undergrad_only=True,
                summary_text="광운대 학부 재학생 2~4인 팀",
            ),
            deadlines=(
                DeadlineSpec(
                    label="참가팀 온라인 접수",
                    kind=DeadlineKind.APPLY,
                    ends_at="2026-12-27T23:59",
                    evidence_quote="신청 마감: 2026년 12월 27일(일) 23:59",
                ),
                DeadlineSpec(
                    label="본 해커톤 행사",
                    kind=DeadlineKind.EVENT,
                    starts_at="2027-01-14",
                    ends_at="2027-01-15",
                    evidence_quote="본 행사: 2027년 1월 14일(목) ~ 1월 15일(금) 기념관",
                ),
            ),
            confidence=0.92,
            is_sample=is_sample,
            analysis_source=source,
            detail_fetched=True,
        ),
        Notice(
            id="seed-intern-ict",
            source_board="kw-job",
            board_label="광운대 취업게시판",
            department="경력개발팀",
            college="",
            title="2027 상반기 현장실습 학점연계 인턴십 (IT·반도체·SW) 모집",
            summary="월 실습지원비 215만원 이상 및 전공선택 최대 15학점 인정. 3~4학년 대상.",
            body_text=(
                "2027 상반기 장기 현장실습 학점연계 인턴십 참여 학생을 모집합니다.\n"
                "- 지원 자격: 3~4학년 재학생 (4학기 이상 이수자)\n"
                "- 실습 지원비: 월 215만원 이상 (기업별 상이)\n"
                "- 학생 지원 마감: 2026년 12월 31일(목) 17:00"
            ),
            source_url="https://www.kw.ac.kr/ko/life/job.jsp",
            posted_at="2026-12-22",
            updated_at="2026-12-22",
            purpose=NoticePurpose.CAREER,
            benefit_text="월 215만원+ · 최대 15학점",
            apply_method="현장실습지원센터 포털 이력서 제출",
            apply_url="https://internship.kw.ac.kr/index.do",
            eligibility=EligibilityCriteria(
                grades=(3, 4),
                undergrad_only=True,
                summary_text="학부 3~4학년 재학생 (4학기 이상 이수)",
            ),
            deadlines=(
                DeadlineSpec(
                    label="학생 지원서 접수",
                    kind=DeadlineKind.APPLY,
                    ends_at="2026-12-31T17:00",
                    evidence_quote="학생 지원 마감: 2026년 12월 31일(목) 17:00",
                ),
            ),
            confidence=0.91,
            is_sample=is_sample,
            analysis_source=source,
            detail_fetched=True,
        ),
    ]


def build_sample_meals() -> list[DailyCafeteriaMenu]:
    """예시 학식 데이터 (과거 배포 DB 정리 검증용)."""
    return [
        DailyCafeteriaMenu(
            date="2026-12-25",
            weekday="금",
            note="",
            corners=(
                MealCorner(
                    name="한식 코너 (동기화 대기)",
                    price="5,500원",
                    operating_time="11:30 ~ 14:00",
                    items=(
                        "실시간 광운대 식단 수집 대기 중",
                        "우측 동기화 버튼으로 즉시 조회 가능",
                    ),
                ),
            ),
        ),
    ]


def build_sample_calendar() -> list[AcademicEvent]:
    """예시 학사일정 데이터 (과거 배포 DB 정리 검증용)."""
    return [
        AcademicEvent(start="2027-02-10", end="2027-02-12", title="다전공·부전공 신청 기간"),
        AcademicEvent(start="2027-02-10", end="2027-02-26", title="2027-1학기 일반휴학 신청 기간"),
        AcademicEvent(start="2027-02-15", end="2027-02-26", title="2027-1학기 등록금 본 납부"),
        AcademicEvent(start="2027-02-18", end="2027-02-19", title="2~4학년 본 수강신청"),
        AcademicEvent(start="2027-03-02", end="2027-03-02", title="2027학년도 1학기 개강"),
        AcademicEvent(start="2027-03-02", end="2027-03-08", title="수강신청 확인 및 정정 기간"),
    ]
