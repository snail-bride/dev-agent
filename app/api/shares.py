"""공유 링크(HMO-9). 에이전트 답 하나를 로그인 없이 읽기 전용으로 보여 준다.

로그인이 필요한 쪽(/shares)은 X-Forwarded-Email이 주인이다. 링크는 로그인한 사용자만 만들고 끊는다.
공개 쪽(/s/{token}, /api/s/{token})은 oauth2-proxy의 로그인 예외 경로다. 그래서
- email 헤더를 읽지 않는다(누가 넣어 보내도 쓰지 않는다).
- 토큰으로 스냅숏 하나만 읽는다. 다른 저장소나 도구에는 닿지 않는다.
- 사진은 스냅숏에 적힌 모자이크 미리보기만, 링크 만든 사람 자격으로 blur에서 받아 내보낸다(저장하지 않음).
  blur 경로와 주인 email은 밖에 내보내지 않고 /api/s/{token}/images/{순번}으로 바꿔 보인다.
- 끊김, 만료, 없음을 구분하지 않고 모두 404다(토큰이 있었는지 알려 주지 않는다).
- 캐시와 검색엔진 수집을 막고, 링크를 눌러 나갈 때 주소(토큰)를 Referer로 넘기지 않는다.
"""
import datetime as dt
import re
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from app.agent.conversations import BLUR_PREVIEW, DEFAULT_SHARE_DAYS, SHARE_DAYS
from app.api.agent import proxy_blur_preview
from app.agent.service import AgentService
from app.deps import get_agent_service

router = APIRouter()

# token_urlsafe(32)는 43자. 모양이 다르면 저장소를 읽지 않고 404로 끝낸다
TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")

PUBLIC_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
}
EXPIRED = "만료됐어요"


def _owner(x_forwarded_email: str | None) -> str:
    if not x_forwarded_email:
        raise HTTPException(status_code=401, detail="로그인해야 링크를 만들 수 있어요")
    return x_forwarded_email


class ShareRequest(BaseModel):
    message_id: int
    days: int = DEFAULT_SHARE_DAYS


async def _find(service: AgentService, message_id: int, owner: str):
    found = await service.conversations.find_message(message_id, owner)
    if found is None:
        raise HTTPException(status_code=404, detail="공유할 답을 찾을 수 없어요")
    return found


@router.post("/shares/preview", summary="링크를 만들면 바깥 사람에게 무엇이 보이는지(저장하지 않음)")
async def preview_share(
        body: ShareRequest,
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> dict:
    _, snapshot = await _find(service, body.message_id, _owner(x_forwarded_email))
    return asdict(snapshot)


@router.post("/shares", status_code=201, summary="내 답 하나로 공유 링크 만들기")
async def create_share(
        body: ShareRequest,
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> dict:
    if body.days not in SHARE_DAYS:
        raise HTTPException(status_code=400, detail=f"유효기간은 {', '.join(map(str, SHARE_DAYS))}일 중에서 골라 주세요")
    owner = _owner(x_forwarded_email)
    conversation_id, snapshot = await _find(service, body.message_id, owner)
    expires_at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=body.days)
    token = await service.conversations.create_share(owner, conversation_id, body.message_id, snapshot, expires_at)
    return {"token": token, "path": f"/s/{token}", "expires_at": expires_at}


@router.get("/shares", summary="내가 공유한 링크(살아 있는 것만)")
async def list_shares(
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> list[dict]:
    return await service.conversations.list_shares(_owner(x_forwarded_email))


@router.delete("/shares/{token}", status_code=204, summary="링크 끊기")
async def revoke_share(
        token: str,
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> None:
    if not await service.conversations.revoke_share(token, _owner(x_forwarded_email)):
        raise HTTPException(status_code=404, detail="링크를 찾을 수 없어요")


# ---- 공개(로그인 없음) ----------------------------------------------------------

@router.get("/api/s/{token}", summary="공유된 스냅숏(로그인 없음)")
async def get_shared(token: str, service: AgentService = Depends(get_agent_service)) -> JSONResponse:
    share = await service.conversations.get_share(token) if TOKEN.match(token) else None
    if share is None:
        return JSONResponse(status_code=404, content={"detail": EXPIRED}, headers=PUBLIC_HEADERS)
    return JSONResponse(content=_public(token, share), headers=PUBLIC_HEADERS)


@router.get("/api/s/{token}/images/{index}", summary="공유된 모자이크 사진(로그인 없음, blur에서 받아 그대로)")
async def get_shared_image(token: str, index: int, request: Request,
                           service: AgentService = Depends(get_agent_service)) -> Response:
    share = await service.conversations.get_share(token) if TOKEN.match(token) else None
    blocks = share["blocks"] if share else []
    m = BLUR_PREVIEW.match(str(blocks[index].get("src") or "")) \
        if 0 <= index < len(blocks) and blocks[index].get("type") == "image" else None
    if m is None:
        return JSONResponse(status_code=404, content={"detail": EXPIRED}, headers=PUBLIC_HEADERS)
    return await proxy_blur_preview(getattr(request.app.state, "blur_client", None), m[1], m[2], share["owner"],
                                    extra_headers=PUBLIC_HEADERS)


@router.get("/s/{token}", include_in_schema=False)
async def shared_page(token: str, request: Request) -> FileResponse:
    """채팅 화면과 같은 index.html. 화면(main.jsx)이 주소를 보고 공유 화면만 그린다."""
    web_dist: Path | None = getattr(request.app.state, "web_dist", None)
    index = web_dist / "index.html" if web_dist else None
    if index is None or not index.is_file():
        raise HTTPException(status_code=404, detail="화면이 없어요")
    return FileResponse(index, media_type="text/html", headers=PUBLIC_HEADERS)


def _public(token: str, share: dict) -> dict:
    """밖에 보이는 모양. 주인 email과 blur 경로는 빼고, 사진은 이 링크의 사진 경로로 바꾼다."""
    blocks = [
        {"type": "image", "caption": b.get("caption", ""), "src": f"/api/s/{token}/images/{i}"}
        if b.get("type") == "image" else b
        for i, b in enumerate(share["blocks"])
    ]
    out = {k: share[k] for k in ("question", "content", "answered_at", "expires_at")}
    out["blocks"] = blocks
    return {k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in out.items()}
