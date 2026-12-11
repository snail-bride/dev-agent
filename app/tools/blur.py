"""blur 도구: 첨부 사진으로 blur-util 작업을 만들고 확인 화면 링크를 돌려준다.

스펙: docs/vision-agent-plan.md "blur-util 에이전트 API".
자동 검출까지만 한다. 확정은 사람이 확인 화면에서 한다(원칙 2).
"""
from __future__ import annotations

import mimetypes

from app.agent.tools import Attachment, Tool, ToolContext, ToolResult
from app.tools import blocks
from app.tools.app_client import AppClient, AppError


def _filename(a: Attachment, index: int) -> str:
    # blur-util은 확장자로 형식을 판단한다. 이름이 없거나 확장자가 없으면 MIME으로 붙인다.
    if "." in a.filename:
        return a.filename
    ext = mimetypes.guess_extension(a.content_type) or ".jpg"
    return f"image{index + 1}{ext}"


def make_blur_tool(client: AppClient) -> Tool:
    async def run(args: dict, ctx: ToolContext) -> ToolResult:
        if not ctx.attachments:
            return ToolResult(for_llm={"error": "첨부된 사진이 없어요. 사진을 함께 보내 달라고 안내하세요."})
        if not ctx.user_email:
            return ToolResult(for_llm={"error": "로그인 정보가 없어 작업을 만들 수 없어요."})

        files = [("file", (_filename(a, i), a.data, a.content_type)) for i, a in enumerate(ctx.attachments)]
        try:
            body = await client.request("POST", "/api/agent/jobs", user_email=ctx.user_email, files=files)
        except AppError as e:
            return ToolResult(for_llm={"error": e.message})

        rejected = body.get("rejected") or []
        result_blocks = [blocks.link(
            "모자이크 확인 화면", body["reviewUrl"],
            "자동 검출까지 했어요. 확인 화면에서 확인하고 받아 가세요.",
        )]
        if rejected:
            result_blocks.append(blocks.table(
                ["파일", "이유"], [[r.get("name"), r.get("reason")] for r in rejected], title="받지 못한 파일"))
        return ToolResult(
            for_llm={"created": True, "accepted": len(body.get("files") or []), "rejected": len(rejected)},
            blocks=result_blocks,
            reply=None if rejected else "모자이크 작업을 만들었어요. 확인 화면에서 확인하고 받아 가세요.",
        )

    return Tool(
        name="blur",
        label="모자이크",
        description="첨부한 사진이나 동영상에서 얼굴을 찾아 모자이크하는 작업을 만든다. "
                    "사용자가 사진의 얼굴, 사람, 개인정보를 가리거나 모자이크해 달라고 할 때 쓴다. 첨부 파일이 있어야 한다.",
        parameters={"type": "object", "properties": {}},
        run=run,
    )
