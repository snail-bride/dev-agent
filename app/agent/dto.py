from typing import Any

from pydantic import BaseModel, Field


class ChatResponse(BaseModel):
    """채팅 한 번의 응답.

    answer: 모델이 쓴 문장.
    blocks: 도구가 만든 화면 블록(link, table, chart 등). 모델을 거치지 않은 도구 결과 그대로다.
    used_tools: 이번 응답에서 실행한 도구 이름, 실행 순서대로.
    conversation_id: 다음 메시지에 실어 보내면 대화가 이어진다.
    message_id: 저장된 이 답의 id. 공유 링크를 만들 때 쓴다.
    """
    answer: str
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    used_tools: list[str] = Field(default_factory=list)
    conversation_id: str | None = None
    message_id: int | None = None
