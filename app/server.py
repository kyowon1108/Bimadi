"""비마디 서버 실행 및 개발 리로드 엔트리."""

from __future__ import annotations

import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import uvicorn

from app.api.app_factory import create_app
from app.config import AppConfig
from app.domain.capacity import HARD_CONNECTIONS


def make_app():
    return create_app(AppConfig.from_env())


def run() -> None:
    cfg = AppConfig.from_env()
    print(f"{cfg.app_name}: 포트 {cfg.port}에서 시작", flush=True)
    app = create_app(cfg)
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=cfg.port,
        log_level="info",
        # 누가 무엇을 찾았는지 남기지 않는다. 개인정보 처리방침에 적은 것과 같아야 한다
        access_log=False,
        # 마지막 방어선. 그 전에 app/api/load_shedder.py가 돌려보내고 센다
        limit_concurrency=HARD_CONNECTIONS,
        # Tailscale이 같은 컨테이너 네트워크에서 넘겨준 방문자 주소만 믿는다
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1,::1",
    )
    server = uvicorn.Server(config)
    container = app.state.container
    container.connections.watch(server.server_state.connections)
    container.logs.attach()
    server.run(sockets=[config.bind_socket(), *_admin_socket(cfg.admin_port)])


def _admin_socket(port: int) -> list[socket.socket]:
    """관리자 화면만 여는 문. 이 컴퓨터 안에서만 닿는다. 못 열어도 서비스는 띄운다."""
    if not port:
        return []
    door = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    door.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        door.bind(("127.0.0.1", port))
        door.listen()  # 다른 프로그램이 쓰고 있으면 서버를 띄우기 전에 여기서 안다
    except (OSError, OverflowError) as exc:
        door.close()
        print(f"[admin] {port}번을 열지 못했다: {exc}", file=sys.stderr, flush=True)
        return []
    return [door]


def _snapshot(root: Path) -> dict[str, float]:
    return {str(p): p.stat().st_mtime for p in root.rglob("*.py")}


def run_with_reload() -> None:
    """개발용. app/ 아래 Python 파일이 바뀌면 서버를 다시 띄운다."""
    root = Path(__file__).resolve().parent
    child = None

    def stop(signum, frame) -> None:
        if child is not None:
            child.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while True:
        seen = _snapshot(root)
        child = subprocess.Popen([sys.executable, "-m", "app"])
        while child.poll() is None and _snapshot(root) == seen:
            time.sleep(0.5)
        if child.poll() is None:
            print("코드가 바뀌어 다시 띄운다", flush=True)
            child.terminate()
            child.wait()
        else:
            while _snapshot(root) == seen:
                time.sleep(0.5)
