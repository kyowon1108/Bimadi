"""환경 변수 기반 애플리케이션 설정 객체."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# 밀린 공지를 몰아서 읽는 기간. 이날이 지나면 하루 한도가 AI_DAILY_CALL_CAP으로 돌아간다
AI_BACKFILL_CAP = 1000
AI_BACKFILL_UNTIL = date(2027, 1, 5)
# 지시문이 바뀌면 열린 공지를 다시 읽는가. 검수를 마친 뒤에 켠다. 켜면 한 판에 한 번만 읽는다
AI_REREAD_OLD_EDITION = False
# 중요한 것이 빠졌을 때 빠진 것만 한 번 더 묻는가. 공지 열에 여섯쯤 두 번 부르게 된다
AI_SECOND_LOOK = True
DEFAULT_PUBLIC_URL = "https://bimadi.app"
ADMIN_PORT = 8090
CLOSED_PORT = 65536  # 없는 포트. 관리자 화면을 어디에서도 열지 않는다
# KW Campus가 서명한 질문 자료를 누구에게나 내보내는 곳
DEFAULT_DATA_URL = "https://l9doaodgw6.execute-api.ap-northeast-2.amazonaws.com"


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_addresses(raw: str | None) -> tuple[str, ...]:
    """쉼표로 나눈 https 주소들. 그 밖의 것은 버린다."""
    found = (one.strip().rstrip("/").lower() for one in (raw or "").split(","))
    return tuple(one for one in found if one.startswith("https://"))


def _parse_int(raw: str | None, default: int, minimum: int = 1) -> int:
    try:
        value = int((raw or "").strip())
    except ValueError:
        return default
    return max(minimum, value)


@dataclass(frozen=True, slots=True)
class AppConfig:
    """불변 설정 객체. 모든 값은 환경 변수에서만 읽는다."""

    app_name: str
    port: int
    data_dir: Path
    static_dir: Path
    build_sha: str
    environment: str
    public_base_url: str
    # 서비스가 전에 쓰던 주소. 여기로 온 화면은 로그인과 찜을 들고 지금 주소로 넘어간다
    old_public_urls: tuple[str, ...]
    session_secret: str
    sync_enabled: bool
    ai_daily_call_cap: int
    ai_backfill_cap: int
    anthropic_api_key: str
    anthropic_model: str
    admin_token: str
    admin_port: int
    tells_moved_deadlines: bool
    follows_deadline_ids: bool
    kw_campus_data_url: str
    crawl_relay_url: str
    crawl_relay_token: str
    crawl_relay_cert: str
    kakao_client_id: str
    kakao_client_secret: str
    kakao_redirect_uri: str
    testing: bool

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bimadi.db"

    @property
    def image_cache_dir(self) -> Path:
        return self.data_dir / "image_cache"

    @property
    def kakao_configured(self) -> bool:
        return bool(self.kakao_client_id and self.kakao_redirect_uri)

    @classmethod
    def from_env(cls) -> AppConfig:
        base_url = (
            os.environ.get("PUBLIC_BASE_URL") or os.environ.get("HOMELAB_URL") or DEFAULT_PUBLIC_URL
        ).rstrip("/")
        data_dir = Path(os.environ.get("DATA_DIR") or "/data")
        default_static = Path(__file__).resolve().parent / "static"
        alt_static = Path(__file__).resolve().parent.parent / "frontend" / "out"
        env_static = os.environ.get("STATIC_DIR")
        if env_static:
            static_dir = Path(env_static)
        elif default_static.exists():
            static_dir = default_static
        else:
            static_dir = alt_static

        testing = _parse_bool(os.environ.get("TESTING"), default=False)

        session_secret = os.environ.get("SESSION_SECRET", "").strip()
        if not session_secret:
            session_secret = _load_or_create_dev_secret(data_dir, testing)

        redirect_uri = (
            os.environ.get("KAKAO_REDIRECT_URI", "").strip()
            or f"{base_url}/api/v1/auth/kakao/callback"
        )

        return cls(
            app_name=(os.environ.get("HOMELAB_NAME") or "bimadi").strip(),
            port=_parse_int(os.environ.get("PORT"), 3000, minimum=0),
            data_dir=data_dir,
            static_dir=static_dir,
            build_sha=(os.environ.get("HOMELAB_SHA") or "dev").strip(),
            environment=(os.environ.get("HOMELAB_ENV") or "dev").strip(),
            public_base_url=base_url,
            old_public_urls=_parse_addresses(os.environ.get("OLD_PUBLIC_URLS")),
            session_secret=session_secret,
            # 학교를 읽는 곳은 운영 하나다. 미리보기까지 읽으면 묻는 횟수가 두 배가 되고,
            # 중계 주소가 없어 집에서 바로 나간다. 배포 전 시험(smoke)은 몇 초만 떠 있다
            sync_enabled=_parse_bool(
                os.environ.get("SYNC_ENABLED"),
                default=not testing and os.environ.get("HOMELAB_ENV") not in {"smoke", "preview"},
            ),
            ai_daily_call_cap=_parse_int(os.environ.get("AI_DAILY_CALL_CAP"), 250),
            ai_backfill_cap=0 if os.environ.get("TESTING") else AI_BACKFILL_CAP,
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip(),
            anthropic_model=(os.environ.get("ANTHROPIC_MODEL") or "claude-sonnet-5-6").strip(),
            admin_token=os.environ.get("ADMIN_TOKEN", "").strip(),
            # 운영에서는 관리자 화면을 이 포트로만 연다. Tailscale 안에서만 이 포트에 닿는다
            admin_port=_admin_port(),
            # 등록한 마감이 바뀌면 알릴지. 켜기 전에 처리방침의 알림 목적도 함께 고친다
            tells_moved_deadlines=_parse_bool(
                os.environ.get("TELL_MOVED_DEADLINES"), default=False
            ),
            # 등록한 마감을 번호로 찾을지. 꺼 두어도 번호는 적는다. 켜면 알림이 가는 날도 달라진다
            follows_deadline_ids=_parse_bool(os.environ.get("FOLLOW_DEADLINE_IDS"), default=False),
            kw_campus_data_url=os.environ.get(
                "KW_CAMPUS_DATA_URL", "" if testing else DEFAULT_DATA_URL
            ).strip(),
            # 학교 홈페이지는 이 서버를 거쳐 읽는다(ops/school-relay). 시험은 나가지 않는다
            crawl_relay_url="" if testing else os.environ.get("CRAWL_RELAY_URL", "").strip(),
            crawl_relay_token="" if testing else os.environ.get("CRAWL_RELAY_TOKEN", "").strip(),
            crawl_relay_cert="" if testing else os.environ.get("CRAWL_RELAY_CERT", "").strip(),
            kakao_client_id=os.environ.get("KAKAO_CLIENT_ID", "").strip(),
            kakao_client_secret=os.environ.get("KAKAO_CLIENT_SECRET", "").strip(),
            kakao_redirect_uri=redirect_uri,
            testing=testing,
        )


def _admin_port() -> int:
    """개발과 시험에서만 0(문을 나누지 않는다). 처음 보는 환경에서는 닫아 두는 쪽이 안전하다."""
    shared = {"dev", "check", "smoke"}
    is_shared = (os.environ.get("HOMELAB_ENV") or "dev").strip() in shared
    port = _parse_int(os.environ.get("ADMIN_PORT"), 0 if is_shared else ADMIN_PORT, minimum=0)
    if port and port == _parse_int(os.environ.get("PORT"), 3000, minimum=0):
        return CLOSED_PORT  # 공개 포트와 같으면 모두에게 열린다
    return port


def _load_or_create_dev_secret(data_dir: Path, testing: bool) -> str:
    if testing:
        return "test-session-secret-not-for-prod"
    secret_path = data_dir / ".session_secret"
    try:
        if secret_path.exists():
            saved = secret_path.read_text(encoding="utf-8").strip()
            if len(saved) >= 32:
                return saved
        data_dir.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_urlsafe(36)
        secret_path.write_text(generated, encoding="utf-8")
        try:
            os.chmod(secret_path, 0o600)
        except OSError:
            pass
        return generated
    except OSError:
        return secrets.token_urlsafe(36)
