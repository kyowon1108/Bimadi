"""KW Campus가 서명해 내보내는 학사 자료를 받는다(`/dist/data/data.json`).

목록의 서명이 KW Campus의 공개키로 맞고, 파일의 크기와 해시가 목록과 같을 때만 쓴다.
보내는 것은 주소뿐이다. 이용자의 정보나 검색어는 보내지 않는다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC_KEY = "QwRJgXfphlR4iZ1gKTfeAZlC5occZx7bgxaVHeAztw0="
FAQ = "knowledge/faq.json"
LINKS = "knowledge/notice_links.json"
SERIES = "1.2"  # 이 판이 읽을 줄 아는 자료 모양
_MAX_LIST = 512 * 1024
_MAX_FILE = 5 * 1024 * 1024
_SHA256 = re.compile(r"[0-9a-f]{64}")


class BadRelease(Exception):
    """서명이나 해시가 맞지 않거나 읽을 수 없는 자료."""


@dataclass(frozen=True, slots=True)
class Release:
    version: int
    files: dict[str, bytes]


class SignedQuestionSource:
    def __init__(
        self, base_url: str, *, client: httpx.Client | None = None, public_key: str = PUBLIC_KEY
    ) -> None:
        self._base = f"{base_url.rstrip('/')}/dist/data" if base_url else ""
        self._client = client
        self._key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key))

    @property
    def configured(self) -> bool:
        return bool(self._base)

    def fetch(self, newer_than: int) -> Release | None:
        """`newer_than`보다 새 판. 없으면 None. 받지 못하면 httpx 오류나 BadRelease를 낸다."""
        client = self._client or httpx.Client(timeout=20.0, follow_redirects=False)
        try:
            manifest = self._verified(self._get(client, "data.json", _MAX_LIST))
            if manifest["data_version"] <= newer_than:
                return None
            files = {}
            for name in (FAQ, LINKS):
                entry = manifest["files"][name]
                body = self._get(client, name, entry["size"])
                if hashlib.sha256(body).hexdigest() != entry["sha256"]:
                    raise BadRelease(f"{name}의 해시가 다르다")
                files[name] = body
            return Release(manifest["data_version"], files)
        finally:
            if self._client is None:
                client.close()

    def _get(self, client: httpx.Client, name: str, cap: int) -> bytes:
        body = bytearray()
        with client.stream("GET", f"{self._base}/{name}") as res:
            if res.status_code != 200:
                raise BadRelease(f"{name}: HTTP {res.status_code}")
            for chunk in res.iter_bytes():
                body += chunk
                if len(body) > cap:
                    raise BadRelease(f"{name}이 너무 크다")
        return bytes(body)

    def _verified(self, body: bytes) -> dict[str, Any]:
        try:
            manifest = json.loads(body)
            signed = {k: v for k, v in manifest.items() if k != "signature"}
            text = json.dumps(signed, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
            self._key.verify(
                base64.b64decode(manifest["signature"]), b"kw-mcp-data:" + text.encode()
            )
            ok = type(manifest["data_version"]) is int and manifest["app"] == SERIES
            for name in (FAQ, LINKS):
                entry = manifest["files"][name]
                ok = ok and type(entry["size"]) is int and 0 < entry["size"] <= _MAX_FILE
                ok = ok and bool(_SHA256.fullmatch(entry["sha256"]))
        except (ValueError, KeyError, TypeError, AttributeError, InvalidSignature) as error:
            raise BadRelease("목록의 서명이나 모양이 맞지 않는다") from error
        if not ok:
            raise BadRelease("읽을 줄 모르는 판이다")
        return manifest
