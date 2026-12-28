from __future__ import annotations

import os

import pytest

from app.adapters.crawler.asset_reader import (
    MAX_IMAGE_CACHE_DISK_BYTES,
    SafeImageCache,
    detect_image_mime,
)
from app.adapters.crawler.board_parsers import (
    AiconWidgetParser,
    CampusPortalParser,
    DepartmentBoardParser,
    MainKwBoardParser,
    clean_notice_title,
)
from app.adapters.crawler.url_guard import AllowlistedUrlGuard, UnsafeUrlError


def test_url_guard_allows_kw_and_blocks_ssrf_and_robots():
    guard = AllowlistedUrlGuard()
    assert (
        guard.validate("https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853")
        == "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853"
    )
    assert guard.validate("http://ce.kw.ac.kr/main/main.php").startswith("https://aicon.kw.ac.kr/")

    with pytest.raises(UnsafeUrlError):
        guard.validate("https://evil.example.com/phishing")
    with pytest.raises(UnsafeUrlError):
        guard.validate("https://kupis.kw.ac.kr/studyroom")
    with pytest.raises(UnsafeUrlError):
        guard.validate("https://job.kw.ac.kr/recommend/list.php")
    with pytest.raises(UnsafeUrlError):
        guard.validate("https://internship.kw.ac.kr/board/view.do?id=1")
    with pytest.raises(UnsafeUrlError):
        guard.validate("https://www.kw.ac.kr/ko/life/../../etc/passwd")


def test_main_board_list_and_detail_parser():
    html = """
    <div class="board-list-box">
      <ul>
        <li class="top-notice">
          <div class="board-text">
            <strong class="category">[학사]</strong>
            <a href="?BoardMode=view&amp;DUID=53853">2027학년도 1학기 휴학 일정 안내</a>
          </div>
          <p class="info">조회수 120 | 작성일 2026-12-20 | 수정일 2026-12-21 | 학사지원팀</p>
        </li>
      </ul>
    </div>
    """
    parser = MainKwBoardParser()
    items = parser.parse_list(html)
    assert len(items) == 1
    assert items[0].notice_id == "53853"
    assert items[0].department == "학사지원팀"
    assert items[0].is_pinned is True

    detail_html = """
    <div class="board-view-box">
      <ul>
        <li class="attachment">
          <a href="/ko/file/guide.pdf">휴학_절차_안내.pdf</a>
          <a href="/ko/file/pass.pdf">최종_합격자_명단.pdf</a>
        </li>
        <li class="contents">
          <p>일반휴학 마감 2027-02-26</p>
          <img src="/uploads/poster.png" alt="포스터" />
          <img src="/images/common/ico_new.gif" alt="new" />
        </li>
      </ul>
    </div>
    """
    detail = parser.parse_detail(
        detail_html, "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853"
    )
    assert "2027-02-26" in detail.body_text
    assert len(detail.attachments) == 2
    assert detail.attachments[0].is_roster_excluded is False
    assert detail.attachments[1].is_roster_excluded is True
    assert len(detail.images) == 1
    assert detail.images[0].alt == "포스터"


def test_aicon_and_department_group_a_parsers():
    aicon_html = """
    <ul>
      <li>
        <a href="../administration/notice.php?admin_mode=read&amp;no=9123">
          소프트웨어학부 졸업작품 발표 안내 2026.12.22
        </a>
      </li>
    </ul>
    """
    aicon_items = AiconWidgetParser().parse_list(aicon_html)
    assert len(aicon_items) == 1
    assert aicon_items[0].department == "소프트웨어학부"
    assert aicon_items[0].college == "인공지능융합대학"

    dept_html = """
    <table class="board_table">
      <tbody>
        <tr class="notice_tr">
          <td>공지</td>
          <td><a href="?BoardMode=view&amp;UID=445">전공 신청 안내</a></td>
          <td>2026-12-19</td>
        </tr>
      </tbody>
    </table>
    """
    dept_items = DepartmentBoardParser().parse_list(
        dept_html,
        board_key="ee",
        board_label="전자공학과",
        host="ee.kw.ac.kr",
        path="/HTML/department/undergrad_info.php",
        group="A",
        college="전자정보공과대학",
    )
    assert len(dept_items) == 1
    assert dept_items[0].notice_id == "dept-ee-445"


def test_cafeteria_and_calendar_parsers():
    meal_html = """
    <table class="tbl-list">
      <thead><tr><th>구분</th><th>2026-12-25 <span class="nowDay">(금)</span></th></tr></thead>
      <tbody>
        <tr>
          <td>
            <span class="dietTitle">광운대 한식</span>
            <span class="dietPrice">(5,500원)</span>
            <span class="dietTime">11:30~14:00</span>
          </td>
          <td><pre>김치찌개\n제육볶음\n쌀밥</pre></td>
        </tr>
      </tbody>
    </table>
    """
    days, note = CampusPortalParser().parse_cafeteria(meal_html)
    assert note == ""
    assert len(days) == 1
    assert days[0].corners[0].name == "한식"
    assert "제육볶음" in days[0].corners[0].items

    cal_html = """
    <div class="schedule-this-yearlist"><ul class="list">
      <li><strong>02.10 ~ 02.12</strong><p>다전공 신청</p></li>
    </ul></div>
    """
    events = CampusPortalParser().parse_calendar(cal_html, 2027)
    assert len(events) == 1
    assert events[0].start == "2027-02-10"
    assert events[0].end == "2027-02-12"


def test_image_magic_detection():
    assert detect_image_mime(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert detect_image_mime(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert detect_image_mime(b"not-an-image") is None


def test_parsers_do_not_fill_missing_posted_date_with_today():
    main_html = """
    <div class="board-list-box">
      <ul>
        <li>
          <div class="board-text">
            <a href="?BoardMode=view&amp;DUID=77777">날짜 없는 메인 공지</a>
          </div>
          <p class="info">조회수 10 | 학사지원팀</p>
        </li>
      </ul>
    </div>
    """
    main_items = MainKwBoardParser().parse_list(main_html)
    assert len(main_items) == 1
    assert main_items[0].posted_at == ""
    assert main_items[0].updated_at == ""

    aicon_html = """
    <ul>
      <li>
        <a href="../administration/notice.php?admin_mode=read&amp;no=8888">
          소프트웨어학부 날짜 미표기 공지
        </a>
      </li>
    </ul>
    """
    aicon_items = AiconWidgetParser().parse_list(aicon_html)
    assert len(aicon_items) == 1
    assert aicon_items[0].posted_at == ""
    assert aicon_items[0].updated_at == ""

    dept_html = """
    <table class="board_table">
      <tbody>
        <tr>
          <td>1</td>
          <td><a href="?BoardMode=view&amp;UID=999">날짜 없는 학과 공지</a></td>
          <td>-</td>
        </tr>
      </tbody>
    </table>
    """
    dept_items = DepartmentBoardParser().parse_list(
        dept_html,
        board_key="ee",
        board_label="전자공학과",
        host="ee.kw.ac.kr",
        path="/HTML/department/undergrad_info.php",
        group="A",
    )
    assert len(dept_items) == 1
    assert dept_items[0].posted_at == ""
    assert dept_items[0].updated_at == ""


def test_parsers_strip_trailing_board_badges_without_erasing_real_title_words():
    assert (
        clean_notice_title("2027학년도 1학기 수강신청 공고 신규게시글")
        == "2027학년도 1학기 수강신청 공고"
    )
    assert (
        clean_notice_title("네트워크 및 정보시스템 일시 중단 안내 신규게시글 Attachment")
        == "네트워크 및 정보시스템 일시 중단 안내"
    )
    assert (
        clean_notice_title("장학금 신청 안내 Attachment 신규게시글 첨부파일") == "장학금 신청 안내"
    )
    # 제목 본래 낱말은 지우지 않는다.
    assert clean_notice_title("신규게시글 작성 이벤트 안내") == "신규게시글 작성 이벤트 안내"
    assert (
        clean_notice_title("영문 이메일 Attachment 작성법 특강")
        == "영문 이메일 Attachment 작성법 특강"
    )
    assert clean_notice_title("지원서 양식 및 첨부파일") == "지원서 양식 및 첨부파일"
    assert clean_notice_title("신청 방법 첨부파일 참조") == "신청 방법 첨부파일 참조"

    main_html = """
    <div class="board-list-box"><ul><li>
      <div class="board-text">
        <strong class="category">[공지]</strong>
        <a href="?BoardMode=view&amp;DUID=55100">
          네트워크 및 정보시스템 일시 중단 안내
          <span class="ico-new">신규게시글</span>
          <span class="ico-file">Attachment</span>
        </a>
      </div>
      <p class="info">조회수 15 | 작성일 2026-12-25 | 정보통신처</p>
    </li></ul></div>
    """
    parsed_main = MainKwBoardParser().parse_list(main_html)
    assert parsed_main[0].title == "네트워크 및 정보시스템 일시 중단 안내"

    aicon_html = """
    <ul><li>
      <a href="../administration/notice.php?admin_mode=read&amp;no=9300">
        소프트웨어학부 2027학년도 1학기 수강신청 공고 신규게시글 Attachment 2026.12.25
      </a>
    </li></ul>
    """
    parsed_aicon = AiconWidgetParser().parse_list(aicon_html)
    assert parsed_aicon[0].title == "2027학년도 1학기 수강신청 공고"

    dept_html = """
    <table class="board_table"><tbody><tr>
      <td>1</td>
      <td><a href="?BoardMode=view&amp;UID=501">졸업논문 제출 안내 첨부파일 신규게시글</a></td>
      <td>2026-12-25</td>
    </tr></tbody></table>
    """
    parsed_dept = DepartmentBoardParser().parse_list(
        dept_html,
        board_key="ee",
        board_label="전자공학과",
        host="ee.kw.ac.kr",
        path="/HTML/department/undergrad_info.php",
        group="A",
    )
    assert parsed_dept[0].title == "졸업논문 제출 안내"


def test_review_a_p_malformed_bracket_urls_and_filename_with_size_label():
    # A: 깨진 대괄호 주소가 섞여도 파서가 죽지 않고 정상 첨부/이미지만 추린다.
    detail_html = """
    <div class="board-view-box">
      <ul>
        <li class="attachment">
          <a href="http://[신청서]/a.hwp">깨진링크.hwp</a>
          <a href="/ko/file/download.jsp?id=99">안내.hwpx (23KB)</a>
        </li>
        <li class="contents">
          <p>정상 본문</p>
          <img src="http://[포스터]/broken.png" alt="깨진포스터" />
          <img src="/uploads/ok.png" alt="정상포스터" />
        </li>
      </ul>
    </div>
    """
    parsed = MainKwBoardParser().parse_detail(
        detail_html, "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53853"
    )
    assert len(parsed.attachments) == 1
    assert parsed.attachments[0].filename == "안내.hwpx (23KB)"
    assert parsed.attachments[0].file_ext == "hwpx"
    assert len(parsed.images) == 1
    assert parsed.images[0].alt == "정상포스터"


def test_the_image_cache_drops_the_oldest_over_200mb(tmp_path):
    assert MAX_IMAGE_CACHE_DISK_BYTES == 200 * 1024 * 1024

    # Q: SafeImageCache는 용량 한도를 넘으면 가장 오래된 파일부터 지운다.
    png1 = b"\x89PNG\r\n\x1a\n" + b"1" * 400
    png2 = b"\x89PNG\r\n\x1a\n" + b"2" * 400
    png3 = b"\x89PNG\r\n\x1a\n" + b"3" * 400
    cache = SafeImageCache(tmp_path / "img_cache", max_cache_bytes=950)
    u1 = "https://www.kw.ac.kr/uploads/1.png"
    u2 = "https://www.kw.ac.kr/uploads/2.png"
    u3 = "https://www.kw.ac.kr/uploads/3.png"
    cache.put(u1, png1)
    b1, _ = cache._paths(u1)
    os.utime(b1, ns=(1_000_000_000, 1_000_000_000))
    cache.put(u2, png2)
    b2, _ = cache._paths(u2)
    os.utime(b2, ns=(2_000_000_000, 2_000_000_000))
    cache.put(u3, png3)

    assert cache.get(u1) is None
    assert cache.get(u2) == (png2, "image/png")
    assert cache.get(u3) == (png3, "image/png")


def test_attachment_filename_strips_leading_attachment_badge():
    from app.adapters.crawler.board_parsers import clean_attachment_filename

    detail_html = """
    <div class="board-view-box">
      <ul>
        <li class="attachment">
          <a href="/ko/file/download.jsp?id=1">
            <span>Attachment</span> 2027학년도_장학안내.hwpx (23KB)
          </a>
          <a href="/uploads/apply_form.hwp"><span>Attachment</span></a>
          <a href="/uploads/Attachment.pdf">Attachment.pdf</a>
        </li>
        <li class="contents"><p>본문</p></li>
      </ul>
    </div>
    """
    parsed = MainKwBoardParser().parse_detail(
        detail_html, "https://www.kw.ac.kr/ko/life/notice.jsp?BoardMode=view&DUID=53900"
    )
    assert len(parsed.attachments) == 3
    assert parsed.attachments[0].filename == "2027학년도_장학안내.hwpx (23KB)"
    assert parsed.attachments[0].file_ext == "hwpx"
    assert parsed.attachments[1].filename == "apply_form.hwp"
    assert parsed.attachments[2].filename == "Attachment.pdf"
    assert clean_attachment_filename("Attachment [붙임1] 신청서.hwp") == "[붙임1] 신청서.hwp"
    assert clean_attachment_filename("Attachment_form.docx") == "Attachment_form.docx"


def test_department_posted_date_comes_from_the_date_column() -> None:
    from app.adapters.crawler.board_parsers import DepartmentBoardParser

    html = (
        '<table class="list_tbl"><tr><td>7</td>'
        '<td><a href="?idx=31">장학 신청 (2025.3.5까지)</a></td>'
        "<td>관리자</td><td>26.12.20</td></tr></table>"
    )
    items = DepartmentBoardParser().parse_list(
        html, board_key="chem", board_label="화학과", host="h", path="/p", group="C"
    )
    assert [i.posted_at for i in items] == ["2026-12-20"]


def test_old_middle_dots_become_the_common_one() -> None:
    from app.adapters.crawler.board_parsers import clean_notice_title

    assert clean_notice_title("전국 장애\u119e비장애 대학생") == "전국 장애·비장애 대학생"
