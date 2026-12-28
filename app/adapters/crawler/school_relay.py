"""학교 홈페이지로 가는 요청을 서울의 중계 서버로 보낸다(`ops/school-relay`).

집 인터넷과 수집을 나누고, 학교가 어디서 오는 요청인지 알 수 있게 늘 같은 주소로 나간다.
중계가 멈추면 받지 못한 것으로 둔다. 직접 가서 받지는 않는다.
"""

from __future__ import annotations

import base64
import ssl
from dataclasses import dataclass, field

import httpx


class RelayDown(httpx.TransportError):
    """학교가 아니라 중계의 문제. 학교 서버가 거절한 것으로 세지 않는다."""


@dataclass(frozen=True, slots=True)
class SchoolRelay:
    """중계 서버 하나. 인증서를 그 서버의 것 하나로 못 박는다."""

    base_url: str
    token: str = field(repr=False)
    tls: ssl.SSLContext = field(repr=False)

    @classmethod
    def from_settings(cls, base_url: str, token: str, cert_b64: str) -> SchoolRelay | None:
        """셋 다 비어 있으면 중계를 쓰지 않는다. 일부만 있으면 직접 나가지 않게 멈춘다."""
        if not (base_url or token or cert_b64):
            return None
        if not (base_url.startswith("https://") and token and cert_b64):
            raise ValueError("CRAWL_RELAY_URL, CRAWL_RELAY_TOKEN, CRAWL_RELAY_CERT를 함께 넣는다")
        pem = base64.b64decode(cert_b64, validate=True).decode("ascii")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.load_verify_locations(cadata=pem)
        return cls(base_url.rstrip("/"), token, tls)

    def transport(self) -> httpx.BaseTransport:
        return _RelayTransport(self)


def goes_to_school(host: str) -> bool:
    return host == "kw.ac.kr" or host.endswith(".kw.ac.kr")


class _RelayTransport(httpx.BaseTransport):
    def __init__(
        self,
        relay: SchoolRelay,
        *,
        through: httpx.BaseTransport | None = None,
        direct: httpx.BaseTransport | None = None,
    ) -> None:
        self._relay = relay
        self._through = through or httpx.HTTPTransport(verify=relay.tls)
        self._direct = direct or httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if not goes_to_school(request.url.host):
            return self._direct.handle_request(request)
        kept = ("user-agent", "accept", "accept-encoding", "accept-language", "referer")
        relayed = httpx.Request(
            "GET",
            f"{self._relay.base_url}/fetch",
            headers={
                **{name: request.headers[name] for name in kept if name in request.headers},
                "Authorization": f"Bearer {self._relay.token}",
                "X-Target": str(request.url),
            },
            extensions=request.extensions,
        )
        try:
            answer = self._through.handle_request(relayed)
        except httpx.TransportError as error:
            raise RelayDown(type(error).__name__) from error
        said = answer.headers.get("x-relay", "")
        if said == "ok":
            return answer
        answer.close()
        if said in {"school-unreachable", "no-address"}:
            raise httpx.ConnectError(said)  # 중계는 멀쩡하고 학교 서버가 답하지 않았다
        raise RelayDown(said or f"http_{answer.status_code}")

    def close(self) -> None:
        self._through.close()
        self._direct.close()
