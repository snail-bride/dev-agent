"""알림(Web Push) 구독과 설정. 주인은 X-Forwarded-Email이다(없으면 401).

알림 기능이 꺼져 있으면(VAPID 키 없음, 시작할 때 확인 실패) config만 꺼짐을 알려 주고 나머지는 404다.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.deps import get_push
from app.push.sender import PushSender, allowed_endpoint
from app.push.store import Subscription

router = APIRouter(prefix="/push")

MAX_ENDPOINT = 2048


def me(x_forwarded_email: Annotated[str | None, Header()] = None) -> str:
    if not x_forwarded_email:
        raise HTTPException(status_code=401, detail="로그인이 필요해요")
    return x_forwarded_email


def enabled(push: PushSender | None = Depends(get_push)) -> PushSender:
    if push is None:
        raise HTTPException(status_code=404, detail="알림을 쓸 수 없어요")
    return push


class Keys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=256)
    auth: str = Field(min_length=1, max_length=256)


class NewSubscription(BaseModel):
    endpoint: str
    keys: Keys


class Endpoint(BaseModel):
    endpoint: str


class Prefs(BaseModel):
    answer: bool | None = None
    room: bool | None = None
    card: bool | None = None


@router.get("/config", summary="알림을 쓸 수 있는지와 VAPID 공개 키")
async def config(request: Request, _: str = Depends(me), push: PushSender | None = Depends(get_push)) -> dict:
    if push is None:
        return {"enabled": False, "public_key": None}
    return {"enabled": True, "public_key": getattr(request.app.state, "push_public_key", None)}


@router.post("/subscriptions", status_code=204, summary="이 기기 구독 등록(같은 endpoint면 주인과 키를 바꾼다)")
async def subscribe(body: NewSubscription, email: str = Depends(me), push: PushSender = Depends(enabled)) -> Response:
    if len(body.endpoint) > MAX_ENDPOINT or not allowed_endpoint(body.endpoint):
        raise HTTPException(status_code=400, detail="알 수 없는 푸시 주소예요")
    await push.store.upsert(Subscription(body.endpoint, email, body.keys.p256dh, body.keys.auth))
    return Response(status_code=204)


@router.delete("/subscriptions", status_code=204, summary="이 기기 구독 지우기(내 것만)")
async def unsubscribe(body: Endpoint, email: str = Depends(me), push: PushSender = Depends(enabled)) -> Response:
    await push.store.delete(body.endpoint, email)
    return Response(status_code=204)


@router.get("/prefs", summary="종류별 알림 켜짐(사람 단위)")
async def get_prefs(email: str = Depends(me), push: PushSender = Depends(enabled)) -> dict:
    return await push.store.prefs(email)


@router.put("/prefs", summary="종류별 알림 바꾸기(온 것만)")
async def put_prefs(body: Prefs, email: str = Depends(me), push: PushSender = Depends(enabled)) -> dict:
    await push.store.set_prefs(email, body.model_dump(exclude_none=True))
    return await push.store.prefs(email)
