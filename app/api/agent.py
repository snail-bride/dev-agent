from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from app.agent import commands
from app.agent.dto import ChatResponse
from app.agent.service import AgentService
from app.agent.tools import Attachment, ToolContext
from app.config import settings
from app.tools.app_client import AppError
from app.tools.blur import PENDING, SAFE_ID
from app.deps import get_agent_service

router = APIRouter()


@router.post("/agent", response_model=ChatResponse, summary="질문 텍스트와 이미지 0장 이상을 받아 에이전트 처리")
async def agent(
        question: Annotated[str, Form(min_length=1, max_length=2000)],
        files: Annotated[list[UploadFile], File()] = [],
        conversation_id: Annotated[str | None, Form(max_length=64)] = None,
        # 이 기기의 알림 구독 endpoint. 있으면 답이 끝났을 때 이 기기로만 알림을 보낸다
        push_endpoint: Annotated[str | None, Form(max_length=2048)] = None,
        # 웹 채팅 앞 oauth2-proxy가 넣어 주는 Keycloak email(원칙 4). 로컬 실행에서는 없을 수 있다.
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> ChatResponse:
    question = question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="질문을 입력해 주세요")
    if len(files) > settings.max_upload_files:
        raise HTTPException(status_code=413, detail=f"이미지는 한 번에 {settings.max_upload_files}장까지 보낼 수 있어요")

    attachments = []
    for f in files:
        if not (f.content_type or "").startswith("image/"):
            raise HTTPException(status_code=415, detail=f"이미지만 보낼 수 있어요: {f.filename}")
        data = await f.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail=f"이미지가 너무 커요: {f.filename}")
        attachments.append(Attachment(filename=f.filename or "image", content_type=f.content_type, data=data))

    ctx = ToolContext(user_email=x_forwarded_email, attachments=attachments)
    return await service.answer(question, ctx, conversation_id, push_endpoint)


@router.get("/commands", summary="채팅 명령어 목록(화면의 / 자동완성용)")
async def list_commands(service: AgentService = Depends(get_agent_service)) -> list[dict]:
    enabled = set(service.registry.names())
    return [
        {"name": "/" + c.names[0], "usage": c.usage, "description": c.description,
         "enabled": commands._TOOL_OF[c.names[0]] in enabled, "room": c.names[0] in commands.ROOM_COMMANDS}
        for c in commands.COMMANDS
    ] + [{"name": "/도움말", "usage": "/도움말", "description": "명령어 목록을 보여 줘요", "enabled": True,
         "room": True}]


# ---- 대화 기록 ----------------------------------------------------------------
# 주인은 X-Forwarded-Email(로그인한 사용자)이다. 남의 대화는 목록에도 없고 열면 404다.

def _owner(x_forwarded_email: str | None) -> str:
    return x_forwarded_email or ""


@router.get("/conversations", summary="내 대화 목록(최근 것부터)")
async def list_conversations(
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> list[dict]:
    return await service.conversations.list(_owner(x_forwarded_email))


@router.get("/conversations/{conversation_id}", summary="대화 하나의 메시지")
async def get_conversation(
        conversation_id: str,
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> dict:
    messages = await service.conversations.messages(conversation_id, _owner(x_forwarded_email))
    if messages is None:
        raise HTTPException(status_code=404, detail="대화를 찾을 수 없어요")
    return {"id": conversation_id, "messages": [asdict(m) for m in messages]}


@router.delete("/conversations/{conversation_id}", status_code=204, summary="대화 지우기")
async def delete_conversation(
        conversation_id: str,
        x_forwarded_email: Annotated[str | None, Header()] = None,
        service: AgentService = Depends(get_agent_service),
) -> None:
    if not await service.conversations.delete(conversation_id, _owner(x_forwarded_email)):
        raise HTTPException(status_code=404, detail="대화를 찾을 수 없어요")



# ---- 모자이크 미리보기 ----------------------------------------------------------
# blur-util의 미리보기를 서버에서 받아 로그인한 본인에게만 내보낸다. 저장하지 않고 캐시도 막는다.
# blur는 X-Agent-User(본인 email)로 소유를 확인하므로 남의 작업은 404다.

def _blur_detail(response, default: str) -> str:
    try:
        detail = response.json().get("detail")
        return detail if isinstance(detail, str) and detail else default
    except ValueError:
        return default


@router.get("/blur/jobs/{job_id}/files/{file_id}/preview", summary="모자이크 미리보기(본인 것만)")
async def blur_preview(
        job_id: str,
        file_id: str,
        request: Request,
        x_forwarded_email: Annotated[str | None, Header()] = None,
) -> Response:
    return await proxy_blur_preview(getattr(request.app.state, "blur_client", None), job_id, file_id, x_forwarded_email)


async def proxy_blur_preview(client, job_id: str, file_id: str, owner_email: str | None,
                             extra_headers: dict[str, str] | None = None) -> Response:
    """blur의 미리보기를 owner_email 본인 자격으로 받아 그대로 내보낸다. 저장하지 않는다.

    공유 링크(/api/s/{token}/images/{i})도 이 함수를 쓴다. 그때 owner_email은 링크를 만든 사람이다.
    """
    if client is None or not owner_email:
        raise HTTPException(status_code=404, detail="미리보기를 볼 수 없어요")
    if not (SAFE_ID.match(job_id) and SAFE_ID.match(file_id)):
        raise HTTPException(status_code=404, detail="미리보기를 볼 수 없어요")
    headers = {"Cache-Control": "no-store", **(extra_headers or {})}

    try:
        job = await client.raw("GET", f"/api/agent/jobs/{job_id}", user_email=owner_email)
        if job.status_code == 404:
            raise HTTPException(status_code=404, detail="만료됐어요. 24시간이 지나면 작업이 지워져요")
        status = next((f.get("status") for f in (job.json().get("files") or []) if str(f.get("id")) == file_id), None)
        preview = await client.raw("GET", f"/api/agent/jobs/{job_id}/files/{file_id}/preview",
                                   user_email=owner_email)
    except AppError as e:
        raise HTTPException(status_code=503, detail=e.message) from e

    if preview.status_code == 404:
        raise HTTPException(status_code=404, detail="만료됐어요. 24시간이 지나면 작업이 지워져요")
    if preview.status_code == 409:
        # 409는 "검출 전"과 "원본을 잃어 다시 올려야 함" 두 경우다. blur의 문구(사용자에게 보여도 되는 한국어)를
        # 그대로 보여 주고, 다시 보기 버튼은 파일이 실제로 처리 중일 때만 띄우게 pending을 알린다.
        return JSONResponse(status_code=409, headers=headers,
                            content={"detail": _blur_detail(preview, "아직 처리 중이에요"),
                                     "pending": status in PENDING})
    if preview.status_code != 200:
        raise HTTPException(status_code=503, detail="미리보기를 받지 못했어요")
    return Response(
        content=preview.content,
        media_type=preview.headers.get("content-type", "image/jpeg"),
        # 상태에 따라 화면이 "자동 모자이크(확인 전)" 또는 "확인됨"을 표시한다
        headers={**headers, "X-Review-Status": status or "unknown"},
    )
