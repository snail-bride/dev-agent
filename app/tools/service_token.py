"""dev-agent 서비스 계정 토큰(Keycloak client_credentials).

토큰은 만료 직전까지 캐시한다. 동시에 여러 도구가 불러도 토큰 요청은 한 번만 나가게 잠근다.
"""
from __future__ import annotations

import asyncio
import time

import httpx

# 만료 이만큼 전에 새로 받는다. 요청이 앱에 닿기 전에 토큰이 만료되는 일을 막는다.
REFRESH_MARGIN_SEC = 30


class ServiceTokenProvider:
    def __init__(self, http: httpx.AsyncClient, token_url: str, client_id: str, client_secret: str,
                 clock=time.monotonic):
        self._http = http
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._clock = clock
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def token(self) -> str:
        async with self._lock:
            if self._token is None or self._clock() >= self._expires_at - REFRESH_MARGIN_SEC:
                await self._fetch()
            return self._token

    async def _fetch(self) -> None:
        response = await self._http.post(
            self._token_url,
            data={"grant_type": "client_credentials"},
            auth=(self._client_id, self._client_secret),
        )
        response.raise_for_status()
        body = response.json()
        self._token = body["access_token"]
        self._expires_at = self._clock() + float(body.get("expires_in", 60))
