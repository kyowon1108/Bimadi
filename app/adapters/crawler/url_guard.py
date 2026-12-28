"""광운대 공지·첨부·이미지 허용 도메인 가드 (SSRF 및 오픈 리다이렉트 방어)."""

from __future__ import annotations

from urllib.parse import unquote, urlsplit, urlunsplit

# kw-campus / kw-mcp 검증 완료 허용 호스트 목록
BOARD_SPECS: tuple[tuple[str, str, str, str, str, str], ...] = (
    # (key, label, host, path, group/mode, server_group)
    ("kw-notice", "광운대 메인 공지", "www.kw.ac.kr", "/ko/life/notice.jsp", "JW", "www"),
    ("kw-job", "광운대 취업게시판", "www.kw.ac.kr", "/ko/life/job.jsp", "JW", "www"),
    ("aicon", "인공지능융합대학", "aicon.kw.ac.kr", "/main/main.php", "AICON", "E3"),
    ("ei", "전자정보공과대학", "ei.kw.ac.kr", "/community/notice.php", "A", "E1"),
    ("ee", "전자공학과", "ee.kw.ac.kr", "/HTML/department/undergrad_info.php", "A", "E1"),
    ("elcomm", "전자통신공학과", "elcomm.kw.ac.kr", "/department/office_notice.php", "A", "E1"),
    ("radiowave", "전자융합공학과", "radiowave.kw.ac.kr", "/community/s_notice.php", "A", "E1"),
    ("electric", "전기공학과", "electric.kw.ac.kr", "/community/s_notice.php", "A", "E1"),
    ("snme", "전자재료공학과", "snme.kw.ac.kr", "/college/college_notice.php", "A", "E1"),
    ("semicon", "반도체시스템공학부", "semicon.kw.ac.kr", "/HTML/community/notice.php", "A", "E1"),
    ("law", "법학부", "law.kw.ac.kr", "/bulletin/notice.php", "A", "E1"),
    ("archi", "건축공학과", "archi.kw.ac.kr", "/community/notice.php", "A", "E1"),
    ("career", "경력개발팀", "job.kw.ac.kr", "/community/notice.php", "A", "E1"),
    ("startup", "창업지원단", "startup.kw.ac.kr", "/communication/notice.php", "A", "E1"),
    ("chss", "인문사회과학대학", "chss.kw.ac.kr", "/notice/news.php", "A", "E3"),
    ("korean", "국어국문학과", "korean.kw.ac.kr", "/community/notice.php", "A", "E2"),
    ("english", "영어산업학과", "english.kw.ac.kr", "/new/bulletin/notice.php", "A", "E3"),
    ("psy", "산업심리학과", "psy.kw.ac.kr", "/community/notice.php", "A", "E2"),
    ("dnaci", "동북아문화산업학부", "dnaci.kw.ac.kr", "/notice/news.php", "A", "E2"),
    ("kwpa", "행정학과", "kwpa.kw.ac.kr", "/notice/faculty.php", "A", "E3"),
    ("biz", "경영대학", "biz.kw.ac.kr", "/community/notice.php", "A", "E3"),
    ("oia", "국제처 유학생", "oia.kw.ac.kr", "/campus/notice.php", "A", "E3"),
    ("kwiie", "한국어교육센터", "kwiie.kw.ac.kr", "/community/notice.php", "A", "E1"),
    ("humanrights", "인권센터", "humanrights.kw.ac.kr", "/community/notice.php", "A", "E3"),
    ("kwlife", "참빛인재대학", "kwlife.kw.ac.kr", "/notice/notice.php", "A", "E3"),
    ("ingenium", "인제니움학부대학", "ingenium.kw.ac.kr", "/inform/notice.php", "A", "E3"),
    ("liberal", "자율전공학부", "liberal.kw.ac.kr", "/bulletin/notice.php", "A", "E3"),
    ("semi", "반도체특성화대학사업단", "semi.kw.ac.kr", "/communication/notice.php", "A", "E3"),
    ("huss", "HUSS 사업단", "huss.kw.ac.kr", "/bulletin/notice.php", "A", "E3"),
    ("inno", "대학혁신사업단", "inno.kw.ac.kr", "/bulletin/notice.php", "A", "E3"),
    ("chemng", "화학공학과", "chemng.kw.ac.kr", "/community/notice.php", "B", "E4"),
    ("sports", "스포츠융합과학과", "sports.kw.ac.kr", "/community/notice.php", "B", "E4"),
    ("chem", "화학과", "chem.kw.ac.kr", "/board/department", "C", "E5"),
)

PAGE_HOSTS = frozenset(
    {
        *(spec[2] for spec in BOARD_SPECS),
        "www.kwuarchitecture.com",
        "www.kwmedia.info",
        "www.kwuaa.com",
        "www.kwu-studentcouncil.co.kr",
        "internship.kw.ac.kr",
        "rule.kw.ac.kr",
        "grad.kw.ac.kr",
        "kwlaw.kw.ac.kr",
        "kwgame.kw.ac.kr",
        "kwsports.kw.ac.kr",
        "kwsee.kw.ac.kr",
    }
)

ASSET_HOSTS = PAGE_HOSTS | frozenset(
    {
        "static.wixstatic.com",
        "lqptfesfsgpdjlzwxhbt.supabase.co",
        "img2.stibee.com",  # 채용 소식지를 통째로 붙여 넣은 글의 포스터
    }
)

HOST_ALIASES: dict[str, str] = {
    "kw.ac.kr": "www.kw.ac.kr",
    "dongmoon.kw.ac.kr": "www.kwuaa.com",
    "kwuaa.com": "www.kwuaa.com",
    "ce.kw.ac.kr": "aicon.kw.ac.kr",
    "cs.kw.ac.kr": "aicon.kw.ac.kr",
    "ic.kw.ac.kr": "aicon.kw.ac.kr",
    "cni.kw.ac.kr": "aicon.kw.ac.kr",
}

ROBOTS_DISALLOWED_HOSTS = frozenset({"kupis.kw.ac.kr", "ontl.kw.ac.kr", "itplusinfo.kw.ac.kr"})
HOST_DISALLOWED_PATHS: dict[str, tuple[str, ...]] = {
    "job.kw.ac.kr": (
        "/recommend/",
        "/mobile/recommend/",
        "/internship/",
        "/job/",
        "/give/story.php",
        "/notice/news.php",
    ),
}

# 이름이 달라도 같은 기계(IP)에 있으면 한 묶음이다. 간격은 묶음마다 센다(2026-12-28 확인)
SERVER_GROUP_OF_HOST: dict[str, str] = {
    "www.kw.ac.kr": "www",
    "aicon.kw.ac.kr": "E3",
    "www.kwuaa.com": "kwuaa",
    "www.kwu-studentcouncil.co.kr": "council",
    "internship.kw.ac.kr": "internship",
    "rule.kw.ac.kr": "rule",
    "www.kwuarchitecture.com": "wix-arch",
    "www.kwmedia.info": "wix-media",
    "grad.kw.ac.kr": "E1",
    "kwlaw.kw.ac.kr": "E3",
    "kwgame.kw.ac.kr": "E3",
    "kwsports.kw.ac.kr": "E3",
    "kwsee.kw.ac.kr": "E3",
    **{spec[2]: spec[5] for spec in BOARD_SPECS},
}


class UnsafeUrlError(ValueError):
    """허용되지 않은 외부 주소 또는 robots 차단 경로."""


class AllowlistedUrlGuard:
    """허용된 광운대 도메인 및 경로만 통과시키는 URL 검증기."""

    def validate(self, raw_url: str, *, asset: bool = False) -> str:
        url = (raw_url or "").strip()
        if not url:
            raise UnsafeUrlError("빈 주소입니다.")
        if "://" not in url:
            raise UnsafeUrlError("절대 HTTP(S) 주소만 허용됩니다.")
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as exc:
            raise UnsafeUrlError("잘못된 URL 형식입니다.") from exc

        if parts.scheme.lower() not in {"http", "https"}:
            raise UnsafeUrlError("HTTP/HTTPS 외 프로토콜은 차단됩니다.")
        if parts.username or parts.password:
            raise UnsafeUrlError("자격 증명이 포함된 URL은 차단됩니다.")
        if port not in {None, 80, 443}:
            raise UnsafeUrlError("비표준 포트는 차단됩니다.")

        host = (parts.hostname or "").lower().rstrip(".")
        host = HOST_ALIASES.get(host, host)
        if host in ROBOTS_DISALLOWED_HOSTS:
            raise UnsafeUrlError(f"{host}는 robots.txt 차단으로 자동 접근하지 않습니다.")

        allowed = ASSET_HOSTS if asset else PAGE_HOSTS
        if host not in allowed:
            raise UnsafeUrlError(f"허용되지 않은 호스트입니다: {host}")

        path = parts.path or "/"
        plain = unquote(path).lower()
        if ".." in plain:
            raise UnsafeUrlError("상위 경로 탐색(..)은 차단됩니다.")
        for prefix in HOST_DISALLOWED_PATHS.get(host, ()):
            if plain.startswith(prefix):
                raise UnsafeUrlError(f"{host}의 금지 경로({prefix})입니다.")

        # internship.kw.ac.kr은 robots.txt 상 /index.do 만 허용
        if host == "internship.kw.ac.kr" and plain not in {"/index.do", "/"}:
            raise UnsafeUrlError("현장실습 사이트는 첫 화면(/index.do)만 허용됩니다.")

        return urlunsplit(("https", host, path, parts.query, ""))

    def can_open(self, url: str) -> bool:
        """누구나 열 수 있는 그림인가. 웹메일 그림을 붙여 넣은 글은 로그인해야 열린다."""
        try:
            self.validate(url, asset=True)
        except UnsafeUrlError:
            return False
        return True

    def server_group(self, url: str) -> str:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
        host = HOST_ALIASES.get(host, host)
        return SERVER_GROUP_OF_HOST.get(host, host)
