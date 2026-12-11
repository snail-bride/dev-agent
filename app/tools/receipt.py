"""receipt 도구: 첨부 영수증 사진을 receipt-ocr에 한 장씩 보내 자동 추출 결과와 확인 링크를 돌려준다.

스펙: docs/vision-agent-plan.md "receipt-ocr 에이전트 API".
OCR 결과는 화면 블록으로만 보낸다. 모델에는 장 수만 알려 준다(원칙 3).
"""
from __future__ import annotations

from app.agent.tools import Tool, ToolContext, ToolResult
from app.tools import blocks
from app.tools.app_client import AppClient, AppError


def _receipt_blocks(body: dict) -> list[dict]:
    result = body.get("result") or {}
    header = blocks.table(
        ["가게", "날짜", "시각", "합계(원)"],
        [[result.get("store"), result.get("date"), result.get("time"), result.get("total")]],
        title="확인 전 자동 결과",
    )
    items = result.get("items") or []
    out = [header]
    if items:
        out.append(blocks.table(
            ["품목", "수량", "단가", "금액"],
            [[i.get("name"), i.get("qty"), i.get("unit_price"), i.get("amount")] for i in items],
            title="품목(확인 전)",
        ))
    out.append(blocks.link(
        "영수증 확인 화면", body["reviewUrl"],
        "확인 화면에서 고쳐 저장해야 가계부 조회에 들어가요.",
    ))
    return out


def make_receipt_tool(client: AppClient) -> Tool:
    async def run(args: dict, ctx: ToolContext) -> ToolResult:
        if not ctx.attachments:
            return ToolResult(for_llm={"error": "첨부된 영수증 사진이 없어요. 사진을 함께 보내 달라고 안내하세요."})
        if not ctx.user_email:
            return ToolResult(for_llm={"error": "로그인 정보가 없어 영수증을 등록할 수 없어요."})

        result_blocks: list[dict] = []
        failed: list[str] = []
        for i, a in enumerate(ctx.attachments):
            try:
                body = await client.request(
                    "POST", "/api/agent/receipts", user_email=ctx.user_email,
                    files={"file": (a.filename, a.data, a.content_type)},
                )
            except AppError as e:
                failed.append(f"{i + 1}번째 사진: {e.message}")  # 파일 이름은 모델에 넘기지 않는다
                continue
            result_blocks.extend(_receipt_blocks(body))

        done = len(ctx.attachments) - len(failed)
        reply = None if failed else (f"영수증 {done}장을 읽었어요. 확인 전 자동 결과예요. "
                                     "확인 화면에서 고쳐 저장해야 가계부 조회에 들어가요.")
        return ToolResult(for_llm={"registered": done, "failed": failed}, blocks=result_blocks, reply=reply)

    return Tool(
        name="receipt",
        label="영수증 정리",
        description="첨부한 영수증 사진에서 가게, 날짜, 합계, 품목을 읽어 가계부에 등록할 준비를 한다. "
                    "결과는 사람이 확인 화면에서 저장해야 확정된다. 첨부 사진이 있어야 한다.",
        parameters={"type": "object", "properties": {}},
        run=run,
    )
