"""한꺼번에 받을 수 있는 만큼. 넘으면 돌려보낸다."""

from __future__ import annotations

MAX_IN_FLIGHT = 400
MAX_CONNECTIONS = 600  # 열어만 두고 쉬는 연결(keep-alive)도 들어간다
HARD_CONNECTIONS = 800  # uvicorn의 한도. 여기까지 오면 앱을 거치지 않고 거절된다
