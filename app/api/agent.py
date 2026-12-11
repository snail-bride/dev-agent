from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile

from app.agent import commands
from app.agent.dto import ChatResponse
from app.agent.service import AgentService
from app.agent.tools import Attachment, ToolContext
from app.config import settings
from app.deps import get_agent_service

router = APIRouter()


@router.post("/agent", response_model=ChatResponse, summary="질문 텍스트와 이미지 0장 이상을 받아 에이전트 처리")
async def agent(
        question: Annotated[str, Form(min_length=1, max_length=2000)],
        files: Annotated[list[UploadFile], File()] = [],
        conversation_id: Annotated[str | None, Form(max_length=64)] = None,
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
    return await service.answer(question, ctx, conversation_id)


@router.get("/commands", summary="채팅 명령어 목록(화면의 / 자동완성용)")
async def list_commands(service: AgentService = Depends(get_agent_service)) -> list[dict]:
    enabled = set(service.registry.names())
    return [
        {"name": "/" + c.names[0], "usage": c.usage, "description": c.description,
         "enabled": commands._TOOL_OF[c.names[0]] in enabled}
        for c in commands.COMMANDS
    ] + [{"name": "/도움말", "usage": "/도움말", "description": "명령어 목록을 보여 줘요", "enabled": True}]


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
