"""홈랩 앱 에이전트 API 공용 호출.

blur-util, receipt-ocr, room-climate 모두 같은 규칙이다.
- Authorization: Bearer <서비스 계정 토큰>
- X-Agent-User: <사용자 Keycloak email> (사용자별 데이터가 있는 앱만, 원칙 4)
- 에러 본문은 {"detail": "<한국어>"}. 사용자에게 그대로 보여도 되는 문장이다.
"""
from __future__ import annotations

from typing import Any

import httpx

from app.tools.service_token import ServiceTokenProvider


class AppError(Exception):
    """앱이 4xx/5xx를 돌려줬거나 닿지 못했다. message는 사용자에게 보여도 되는 한국어다."""

    def __init__(self, status: int | None, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
        if isinstance(detail, str) and detail:
            return detail
    except ValueError:
        pass
    return f"요청이 실패했어요(HTTP {response.status_code})"


class AppClient:
    def __init__(self, http: httpx.AsyncClient, tokens: ServiceTokenProvider, base_url: str, app_name: str):
        self._http = http
        self._tokens = tokens
        self._base_url = base_url.rstrip("/")
        self.app_name = app_name

    async def raw(self, method: str, path: str, *, user_email: str | None = None, **kwargs) -> httpx.Response:
        """상태 코드를 그대로 돌려준다. 이미지처럼 JSON이 아닌 응답이나 상태별로 다르게 처리할 때 쓴다."""
        headers = {"Authorization": f"Bearer {await self._tokens.token()}"}
        if user_email:
            headers["X-Agent-User"] = user_email
        try:
            return await self._http.request(method, self._base_url + path, headers=headers, **kwargs)
        except httpx.HTTPError as e:
            raise AppError(None, f"{self.app_name}에 연결하지 못했어요") from e

    async def request(self, method: str, path: str, *, user_email: str | None = None, **kwargs) -> Any:
        response = await self.raw(method, path, user_email=user_email, **kwargs)
        if response.status_code >= 400:
            raise AppError(response.status_code, _detail(response))
        return response.json()
