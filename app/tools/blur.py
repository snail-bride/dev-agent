"""blur 도구(모자이크): 첨부 사진으로 blur-util 작업을 만들고, 자동 모자이크 결과를 채팅에 바로 보여 준다.

스펙: docs/vision-agent-plan.md "blur-util 에이전트 API", 미리보기는 blur-util PR #6.
- POST 201 직후에는 검출 전(queued)이라 작업 상태를 폴링한다. 사진은 보통 몇 초.
- 사진이 끝나면 image 블록으로 미리보기를 보여 준다. 사진은 dev-agent가 서버에서 받아 본인에게만 내보낸다
  (app/api/agent.py의 /blur/... 경로). 저장하지 않는다.
- 확정은 사람이 한다(원칙 2): 사진에 "자동 모자이크(확인 전)"를 표시하고, 고칠 때만 확인 화면으로 간다.
- 동영상은 몇 분 걸리고 미리보기가 없어서 지금처럼 링크로 둔다.
"""
from __future__ import annotations

import asyncio
import mimetypes
import re
import time

from app.agent.tools import Attachment, Tool, ToolContext, ToolResult
from app.tools import blocks
from app.tools.app_client import AppClient, AppError


def _filename(a: Attachment, index: int) -> str:
    # blur-util은 확장자로 형식을 판단한다. 이름이 없거나 확장자가 없으면 MIME으로 붙인다.
    if "." in a.filename:
        return a.filename
    ext = mimetypes.guess_extension(a.content_type) or ".jpg"
    return f"image{index + 1}{ext}"


POLL_INTERVAL_SEC = 1.5
POLL_TIMEOUT_SEC = 90          # 채팅 응답이 너무 늦지 않게. 넘으면 링크로 안내한다
PENDING = {"queued", "detecting"}
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def preview_path(job_id: str, file_id: str) -> str:
    """화면이 부르는 dev-agent 경로. blur 경로에 그대로 붙이므로 id 모양을 검사한다."""
    return f"/blur/jobs/{job_id}/files/{file_id}/preview"


async def _wait_for_photos(client: AppClient, job_id: str, email: str, sleep, clock) -> dict | None:
    """사진 파일의 검출이 모두 끝난 작업 상태를 돌려준다. 시간이 넘으면 None."""
    deadline = clock() + POLL_TIMEOUT_SEC
    while True:
        job = await client.request("GET", f"/api/agent/jobs/{job_id}", user_email=email)
        photos = [f for f in job.get("files") or [] if f.get("kind") == "photo"]
        if all(f.get("status") not in PENDING for f in photos):
            return job
        if clock() >= deadline:
            return None
        await sleep(POLL_INTERVAL_SEC)


def make_blur_tool(client: AppClient, sleep=asyncio.sleep, clock=time.monotonic) -> Tool:
    async def run(args: dict, ctx: ToolContext) -> ToolResult:
        if not ctx.attachments:
            return ToolResult(for_llm={"error": "첨부된 사진이 없어요. 사진을 함께 보내 달라고 안내하세요."})
        if not ctx.user_email:
            return ToolResult(for_llm={"error": "로그인 정보가 없어 작업을 만들 수 없어요."})

        files = [("file", (_filename(a, i), a.data, a.content_type)) for i, a in enumerate(ctx.attachments)]
        try:
            body = await client.request("POST", "/api/agent/jobs", user_email=ctx.user_email, files=files)
            job_id = body["jobId"]
            job = await _wait_for_photos(client, job_id, ctx.user_email, sleep, clock)
        except AppError as e:
            return ToolResult(for_llm={"error": e.message})

        review_url = body["reviewUrl"]
        rejected = body.get("rejected") or []
        result_blocks: list[dict] = []
        if job is None:
            result_blocks.append(blocks.link("모자이크 확인 화면", review_url, "아직 처리 중이에요. 조금 뒤 확인 화면에서 볼 수 있어요."))
            reply = "모자이크 작업을 만들었는데 아직 처리 중이에요. 확인 화면에서 볼 수 있어요."
        else:
            photos = [f for f in job.get("files") or [] if f.get("kind") == "photo"]
            videos = [f for f in job.get("files") or [] if f.get("kind") == "video"]
            failed = [f for f in photos if f.get("status") == "failed"]
            for f in photos:
                if f.get("status") == "failed" or not (SAFE_ID.match(job_id) and SAFE_ID.match(str(f.get("id")))):
                    continue
                result_blocks.append(blocks.image(
                    preview_path(job_id, str(f["id"])), caption=f.get("name") or "",
                    link=review_url, link_label="편집하기"))
            notes = []
            if failed:
                notes.append(f"{len(failed)}장은 처리하지 못했어요")
            if videos:
                notes.append("동영상은 몇 분 걸려요. 끝나면 확인 화면에서 받아 가세요")
            if failed or videos or not photos:
                result_blocks.append(blocks.link("모자이크 확인 화면", review_url, ". ".join(notes)))
            reply = "모자이크했어요. 자동 결과라 빠진 곳이 있으면 '편집하기'에서 고쳐 주세요."
            if notes:
                reply += " " + ". ".join(notes) + "."
        if rejected:
            result_blocks.append(blocks.table(
                ["파일", "이유"], [[r.get("name"), r.get("reason")] for r in rejected], title="받지 못한 파일"))
        return ToolResult(
            for_llm={"created": True, "accepted": len(body.get("files") or []), "rejected": len(rejected),
                     "ready": job is not None},
            blocks=result_blocks,
            reply=None if rejected else reply,
        )

    return Tool(
        name="blur",
        label="모자이크",
        description="첨부한 사진이나 동영상에서 얼굴을 찾아 모자이크하는 작업을 만든다. "
                    "사용자가 사진의 얼굴, 사람, 개인정보를 가리거나 모자이크해 달라고 할 때 쓴다. 첨부 파일이 있어야 한다.",
        parameters={"type": "object", "properties": {}},
        run=run,
    )
