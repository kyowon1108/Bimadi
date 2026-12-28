"""본문에서 신청하는 곳을 고른다. 실제 공지의 링크로 확인한다."""

from __future__ import annotations

import pytest

from app.domain.apply_link import pick_apply_link, written_apply_link

FORM = "https://forms.gle/6nFcXyiKqTWDuE5h9"
OTHER_FORM = "https://forms.gle/JCsc9do8NWML9m3s8"


def _links(*pairs: tuple[str, str]) -> list[dict[str, object]]:
    return [{"url": url, "text": text or url} for url, text in pairs]


@pytest.mark.parametrize(
    ("links", "method", "picked"),
    [
        ([("https://luxrobo.com", ""), (FORM, "")], "이력서 준비 → 구글폼 신청 → 면접", FORM),
        ([(FORM, ""), (FORM, "")], "구글폼 제출", FORM),
        (
            [
                ("https://www.kw.ac.kr/ko/life/facility10.jsp", "장소사용 신청 안내 바로가기"),
                ("https://klas.kw.ac.kr/std/a.do", "장소사용 신청하기 클릭"),
            ],
            "온라인 신청 → 신청서 방문 제출",
            "https://klas.kw.ac.kr/std/a.do",
        ),
        (
            [("https://event.stibee.com/v2/click/x", "jobs.jti.com")],
            "jobs.jti.com → Korea 검색 → 서류 첨부 지원",
            "https://jobs.jti.com",
        ),
        (
            [("http://www.kosaf.go.kr", ""), ("http://mo.kosaf.go.kr/apps", "")],
            "재단 회원가입 → 누리집·앱 신청",
            "http://www.kosaf.go.kr",
        ),
        ([(FORM, "")], "K-MOOC 가입 → 강좌 수강신청 → 구글설문 제출", FORM),
        (
            [
                ("https://vvd.bz/short", "https://vvd.bz/short"),
                ("https://kwmooc.kw.ac.kr/", "https://kwmooc.kw.ac.kr/"),
            ],
            "KW-MOOC 통합로그인 → 교육 강좌 신청 → 수강·퀴즈·조사",
            "https://kwmooc.kw.ac.kr/",
        ),
        (
            [("https://internship.kw.ac.kr/", "https://internship.kw.ac.kr/")],
            "서류·학과장 서명 → PDF 업로드 → 종료 후 보고서",
            "https://internship.kw.ac.kr/",
        ),
    ],
)
def test_picks_the_place_to_apply(links, method, picked) -> None:
    assert pick_apply_link(_links(*links), method) == picked


@pytest.mark.parametrize(
    ("links", "method"),
    [
        ([(FORM, ""), (OTHER_FORM, "")], "구글폼 직접 신청"),  # 프로그램마다 폼이 다르다
        ([("https://naver.me/GwfrE4lj", "최종 논문제목 변경여부 입력후 제출")], "논문 온라인 제출"),
        ([("https://www.kmstech.co.kr", "")], "이력서 작성 → 이메일 제출"),
        ([("https://www.kw.ac.kr/include/Download.jsp?fuid=1", "다운로드")], "온라인 신청"),
        ([("http://www.ikdream.kr)/", "www.ikdream.kr)")], "홈페이지 신청"),
        ([("https://a.or.kr", ""), ("https://b.ac.kr", "")], "시스템 로그인 → 신청"),
        ([("https://klas.kw.ac.kr/ext/doc.do", "")], "합격자 조회 → 고지서 출력"),
        ([("javascript:alert(1)", "신청하기")], "온라인 신청"),
        ([], "온라인 신청"),
        ([("https://center.or.kr", "취업지원센터")], "이력서 작성 → 이메일 제출"),
        ([("https://a.or.kr", "")], "지원서 작성 → 1.15까지 행정실 제출"),
        ([("https://a.or.kr", "")], "홈페이지 공고 확인 → 학생복지팀 제출"),
        ([("https://klas.kw.ac.kr/", "")], "KLAS에서 성적표 출력 → 학과사무실 제출"),
        ([(FORM, "만족도 조사")], "플랫폼 접속 → 신청"),
        ([(FORM, "문의하기")], "구글폼 신청"),
        ([("https://a.or.kr/place", ""), ("https://a.or.kr/map", "")], "홈페이지 신청"),
        ([("https://www.instagram.com/kw", "")], "홈페이지 신청"),
        ([(FORM, "")], ""),
    ],
)
def test_leaves_it_alone_when_unsure(links, method) -> None:
    assert pick_apply_link(_links(*links), method) == ""


def test_trims_what_was_stuck_to_the_address() -> None:
    assert pick_apply_link(_links((FORM + "에서", ""), (FORM + ").", "")), "구글폼 제출") == FORM
    page = "https://www.korail.com/apply/1"
    assert pick_apply_link(_links((page, "korail.com")), "홈페이지 지원") == page


def test_picks_written_address_near_apply_words_and_ignores_others() -> None:
    body = {
        "blocks": [
            {
                "text": (
                    "- 활동혜택 : 봉사시간 인정\n"
                    "- 신청방법 : 자원봉사 홈페이지 온라인 신청(https://volunteer.example.org/kor/)"
                )
            }
        ],
        "links": [],
    }
    assert (
        pick_apply_link([], "자원봉사 홈페이지 접속 → 온라인 신청", body=body)
        == "https://volunteer.example.org/kor/"
    )

    bare_domain_body = {
        "blocks": [
            {
                "text": (
                    "사. 신청방법: 청년포털(youth.example.go.kr/main.do)홈페이지를 통한 온라인 접수"
                )
            }
        ],
        "links": [],
    }
    assert (
        pick_apply_link([], "청년포털 온라인 접수 → 서류 제출", body=bare_domain_body)
        == "https://youth.example.go.kr/main.do"
    )

    # 참고 링크와 접수 링크가 함께 있으면 신청·접수가 가까이 적힌 하나만 고른다
    two_links_body = {
        "blocks": [
            {"text": "8) 접수방법 : 외부접속시스템 로그인 후 신청"},
            {"text": "외부접속시스템 : https://apply.example.ac.kr/outer/index.html"},
            {"text": "※ 공동실험실습관 홈페이지 참고\nhttps://lab.example.ac.kr"},
        ],
        "links": [
            {
                "text": "https://apply.example.ac.kr/outer/index.html",
                "url": "https://apply.example.ac.kr/outer/index.html",
                "block": 1,
                "nth": 0,
            },
            {
                "text": "https://lab.example.ac.kr",
                "url": "https://lab.example.ac.kr/",
                "block": 2,
                "nth": 0,
            },
        ],
    }
    assert (
        pick_apply_link(
            two_links_body["links"],
            "외부접속 로그인 → 교육 신청",
            body=two_links_body,
        )
        == "https://apply.example.ac.kr/outer/index.html"
    )

    # 서식 내려받기, 게시판 제목 링크, 과정마다 다른 여러 구글폼은 잇지 않는다
    form_download_body = {
        "blocks": [
            {"text": "지원방법: 대표누리집(https://www.example.go.kr)의 양식을 작성하여 제출"}
        ],
        "links": [],
    }
    assert pick_apply_link([], "누리집 양식 받기 → 이메일 제출", body=form_download_body) == ""
    assert (
        pick_apply_link(
            _links(("https://aicon.kw.ac.kr/notice.php?admin_mode=read&no=1", "공지 제목")),
            "홈페이지 신청",
        )
        == ""
    )
    multi_form_body = {
        "blocks": [
            {"text": "<과정 A>\n신청방법 : 구글폼 직접 신청\n(https://forms.gle/formA11111)"},
            {"text": "<과정 B>\n신청방법 : 구글폼 직접 신청\n(https://forms.gle/formB22222)"},
        ],
        "links": [
            {
                "text": "https://forms.gle/formA11111",
                "url": "https://forms.gle/formA11111",
                "block": 0,
                "nth": 0,
            },
            {
                "text": "https://forms.gle/formB22222",
                "url": "https://forms.gle/formB22222",
                "block": 1,
                "nth": 0,
            },
        ],
    }
    assert (
        pick_apply_link(multi_form_body["links"], "과정 선택 → 구글폼 신청", body=multi_form_body)
        == ""
    )


COURSES = """신청 방법: 아래 과정별 링크에서 신청
- A과정(초급): https://forms.gle/courseA
- B과정(중급): {second}
"""


@pytest.mark.parametrize(
    ("body_text", "method", "picked"),
    [
        # 다 들은 뒤에 내는 설문은 신청하는 곳이 아니다
        (
            "신청 홈페이지: https://portal.example.kr\n수강 완료 후 설문: https://forms.gle/after1",
            "홈페이지 회원가입 → 수강신청 → 수강 완료 후 구글폼 제출",
            "https://portal.example.kr",
        ),
        ("참여 후 설문조사 및 의견 제출: https://forms.gle/survey99", "구글폼 제출", ""),
        # 안내문도 같은 주소로 나눠 준다
        (
            "신청 안내문: https://docs.google.com/document/d/abc123/edit",
            "포스터 QR 구글폼 신청",
            "",
        ),
        # 과정마다 폼이 다르다. 하나가 어디로 가는지 모르는 주소여도 그렇다
        (COURSES.format(second="https://forms.gle/courseB"), "구글폼 신청", ""),
        (COURSES.format(second="신청 링크 https://naver.me/xyz"), "구글폼 신청", ""),
        # QR로만, 방문으로만 받는 공지의 안내 페이지
        (
            "신청 방법: 포스터 내 QR코드 스캔\n자세한 안내는 https://program.or.kr/info 참고",
            "포스터 QR코드 스캔",
            "",
        ),
        (
            "신청 방법: 홈페이지(https://example.kr/guide)에서 신청서 확인 후 행정실 방문",
            "신청서 작성 후 행정실 방문",
            "",
        ),
        ("신청 링크: https://han.gl/abc", "온라인 신청", ""),
        ("신청 링크: https://forms.gle/abc123(신청)", "구글폼 신청", "https://forms.gle/abc123"),
        (
            "신청 홈페이지: https://www.example.or.kr/a\n모바일 신청 링크: https://m.example.or.kr/a",
            "홈페이지 온라인 신청",
            "https://www.example.or.kr/a",
        ),
    ],
)
def test_written_addresses_are_followed_only_when_sure(body_text, method, picked) -> None:
    assert pick_apply_link([], method, body_text=body_text) == picked


@pytest.mark.parametrize(
    ("address", "method", "source", "saw", "expected"),
    [
        (
            "www.kosaf.go.kr",
            "누리집에서 신청",
            "신청: www.kosaf.go.kr",
            False,
            "https://www.kosaf.go.kr",
        ),
        (
            "https://apply.or.kr/a",
            "온라인 신청",
            "주소 https://apply.or.kr/a 로",
            False,
            "https://apply.or.kr/a",
        ),
        # 원문에 없는 주소는 AI가 기억해 낸 것이다
        ("https://www.kosaf.go.kr", "누리집에서 신청", "한국장학재단에서 신청", False, ""),
        # 포스터에서만 본 주소는 아무나 받을 수 없는 주소만 쓴다
        ("www.mma.go.kr", "누리집에서 신청", "포스터 참고", True, "https://www.mma.go.kr"),
        ("www.rhof.or.kr", "누리집에서 신청", "포스터 참고", True, ""),
        # 앞뒤 글자가 빠지면 남의 사이트다. 파이썬과 브라우저가 다르게 읽는 주소도 버린다
        ("https://example.org/a", "온라인 신청", "https://myexample.org/a", False, ""),
        ("https://a.or.kr/Form", "온라인 신청", "https://a.or.kr/form", False, ""),
        (r"https://other.example\@school.ac.kr/a", "온라인 신청", "", True, ""),
        ("https://school.ac.kr@other.kr/a", "온라인 신청", "", True, ""),
        ("https://example.com", "온라인 신청", "example.company/a", False, ""),
        ("https://a.or.kr/#/B", "온라인 신청", "https://a.or.kr/#/A", False, ""),
        (
            "https://a.or.kr/b",
            "온라인 신청",
            "https://a.or.kr/\nb 에서",
            False,
            "",
        ),
        # 원문에 적힌 짧은 주소는 그대로 쓰고, 그림에서 읽은 짧은 주소는 쓰지 않는다
        (
            "https://naver.me/Ab1",
            "네이버 폼",
            "신청 https://naver.me/Ab1",
            False,
            "https://naver.me/Ab1",
        ),
        ("https://naver.me/Ab1", "네이버 폼", "포스터 참고", True, ""),
        # 손으로 내는 신청은 주소가 없다
        ("www.kw.ac.kr", "행정실 방문 제출", "www.kw.ac.kr", False, ""),
        ("없음", "온라인 신청", "없음", False, ""),
    ],
)
def test_address_copied_by_the_reader_must_be_in_the_source(
    address, method, source, saw, expected
) -> None:
    assert written_apply_link(address, method, source, saw_images=saw) == expected
