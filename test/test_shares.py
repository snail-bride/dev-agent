"""공유 링크(HMO-9): 만들기, 목록, 끊기, 공개 조회. 메모리 저장소와 가짜 LLM으로 돈다."""
import datetime as dt

import pytest
from starlette.testclient import TestClient

from app.agent.conversations import ChatMessage, MemoryConversationRepo, StoredConversation, snapshot_blocks
from app.agent.service import AgentService
from app.agent.tools import ToolRegistry
from app.deps import get_agent_service
from app.llm.base import LLMTurn
from app.main import app
from test.conftest import FakeChatLLM

ME = {"X-Forwarded-Email": "me@x"}
OTHER = {"X-Forwarded-Email": "other@x"}

CHART = {"type": "chart", "kind": "line", "title": "온습도", "unit": "°C", "link": "https://climate.hahamomo.com/v/1",
         "series": [{"name": "거실", "style": "solid", "points": [{"t": "2026-12-11T00:00:00+09:00", "v": 22.4}]}]}
TABLE = {"type": "table", "title": "12월", "columns": ["가게", "금액"], "rows": [["편의점", 3200]], "sql": "SELECT 1"}
IMAGE = {"type": "image", "src": "/blur/jobs/j1/files/f1/preview", "caption": "모자이크",
         "link": "https://blur.hahamomo.com/review/j1", "linkLabel": "확인 화면"}
LINK = {"type": "link", "title": "확인 화면", "url": "https://blur.hahamomo.com/review/j", "description": ""}


@pytest.fixture
def repo():
    return MemoryConversationRepo()


@pytest.fixture
def client(repo):
    service = AgentService(llm=FakeChatLLM([LLMTurn(text="안녕")]), registry=ToolRegistry(), conversations=repo)
    app.dependency_overrides[get_agent_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


async def _answer(repo, owner="me@x", conv_id="c1", blocks=None) -> int:
    agent = ChatMessage("agent", "거실은 22.4도예요", blocks=blocks if blocks is not None else [CHART, TABLE, IMAGE, LINK])
    await repo.save_turn(StoredConversation(conv_id, owner, "온습도 보여줘"), ChatMessage("user", "온습도 보여줘"), agent)
    return agent.id


def test_snapshot_keeps_chart_table_image_without_private_fields():
    odd_image = {"type": "image", "src": "https://elsewhere/x.jpg"}
    out = snapshot_blocks([CHART, TABLE, IMAGE, LINK, odd_image, {"type": "future"}])
    assert [b["type"] for b in out] == ["chart", "table", "image"]
    assert "link" not in out[0] and out[0]["series"] == CHART["series"]
    assert "sql" not in out[1] and out[1]["rows"] == TABLE["rows"]
    assert out[2] == {"type": "image", "src": IMAGE["src"], "caption": "모자이크"}  # 사진은 경로만, 확인 화면 링크 없음
    assert "link" in CHART and "sql" in TABLE  # 원본 메시지는 그대로다


@pytest.mark.asyncio
async def test_create_list_open_revoke(client, repo):
    mid = await _answer(repo)

    preview = client.post("/shares/preview", json={"message_id": mid}, headers=ME).json()
    assert preview["question"] == "온습도 보여줘" and [b["type"] for b in preview["blocks"]] == ["chart", "table", "image"]
    assert preview["blocks"][2]["src"] == IMAGE["src"]  # 미리보기는 본인이라 원래 경로로 본다
    assert await repo.list_shares("me@x") == []  # 미리보기는 저장하지 않는다

    res = client.post("/shares", json={"message_id": mid}, headers=ME)
    assert res.status_code == 201
    token, path = res.json()["token"], res.json()["path"]
    assert path == f"/s/{token}" and len(token) == 43
    expires = dt.datetime.fromisoformat(res.json()["expires_at"])
    assert dt.timedelta(days=6, hours=23) < expires - dt.datetime.now(dt.timezone.utc) <= dt.timedelta(days=7)

    [listed] = client.get("/shares", headers=ME).json()
    assert listed["token"] == token and listed["title"] == "온습도 보여줘"
    assert client.get("/shares", headers=OTHER).json() == []

    # 로그인 헤더 없이 열린다
    public = client.get(f"/api/s/{token}")
    assert public.status_code == 200
    assert public.headers["cache-control"] == "no-store" and "noindex" in public.headers["x-robots-tag"]
    body = public.json()
    assert body["content"] == "거실은 22.4도예요" and [b["type"] for b in body["blocks"]] == ["chart", "table", "image"]
    assert body["blocks"][2] == {"type": "image", "caption": "모자이크", "src": f"/api/s/{token}/images/2"}
    assert set(body) == {"question", "content", "blocks", "answered_at", "expires_at"}  # 주인, 대화 id는 안 나간다
    assert "me@x" not in public.text and "/blur/" not in public.text

    assert client.delete(f"/shares/{token}", headers=OTHER).status_code == 404  # 남의 링크는 못 끊는다
    assert client.get(f"/api/s/{token}").status_code == 200
    assert client.delete(f"/shares/{token}", headers=ME).status_code == 204
    gone = client.get(f"/api/s/{token}")
    assert gone.status_code == 404 and gone.json() == {"detail": "만료됐어요"}
    assert client.get("/shares", headers=ME).json() == []


@pytest.mark.asyncio
async def test_cannot_share_someone_elses_or_user_message(client, repo):
    mid = await _answer(repo)
    assert client.post("/shares", json={"message_id": mid}, headers=OTHER).status_code == 404
    assert client.post("/shares/preview", json={"message_id": mid}, headers=OTHER).status_code == 404
    assert client.post("/shares", json={"message_id": mid - 1}, headers=ME).status_code == 404  # 사용자 질문
    assert client.post("/shares", json={"message_id": 9999}, headers=ME).status_code == 404


@pytest.mark.asyncio
async def test_login_required_to_create_and_list(client, repo):
    mid = await _answer(repo, owner="")
    assert client.post("/shares", json={"message_id": mid}).status_code == 401
    assert client.get("/shares").status_code == 401
    assert client.delete("/shares/x").status_code == 401


@pytest.mark.asyncio
async def test_days_must_be_allowed(client, repo):
    mid = await _answer(repo)
    assert client.post("/shares", json={"message_id": mid, "days": 365}, headers=ME).status_code == 400
    assert client.post("/shares", json={"message_id": mid, "days": 30}, headers=ME).status_code == 201


@pytest.mark.asyncio
async def test_expired_link_shows_nothing(client, repo):
    mid = await _answer(repo)
    conv_id, snap = await repo.find_message(mid, "me@x")
    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)
    token = await repo.create_share("me@x", conv_id, mid, snap, past)
    res = client.get(f"/api/s/{token}")
    assert res.status_code == 404 and "거실" not in res.text
    assert await repo.list_shares("me@x") == []


@pytest.mark.asyncio
async def test_deleting_conversation_removes_its_links(client, repo):
    mid = await _answer(repo)
    token = client.post("/shares", json={"message_id": mid}, headers=ME).json()["token"]
    assert client.delete("/conversations/c1", headers=ME).status_code == 204
    assert client.get(f"/api/s/{token}").status_code == 404


def test_public_paths_reject_odd_tokens_without_reading(client):
    for bad in ["short", "x" * 44, "a" * 42 + "!"]:
        res = client.get(f"/api/s/{bad}")
        assert res.status_code == 404


@pytest.mark.asyncio
async def test_public_page_serves_index_with_noindex(client, tmp_path):
    (tmp_path / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
    old = app.state.web_dist
    app.state.web_dist = tmp_path
    try:
        res = client.get("/s/" + "a" * 43)
    finally:
        app.state.web_dist = old
    assert res.status_code == 200 and 'id="root"' in res.text
    assert res.headers["x-robots-tag"].startswith("noindex") and res.headers["referrer-policy"] == "no-referrer"


def test_chat_response_carries_message_id_for_sharing(client):
    res = client.post("/agent", data={"question": "안녕"}, headers=ME).json()
    assert isinstance(res["message_id"], int)
    conv = client.get(f"/conversations/{res['conversation_id']}", headers=ME).json()
    assert conv["messages"][-1]["id"] == res["message_id"]


@pytest.mark.asyncio
async def test_shared_image_comes_from_blur_as_owner(client, repo):
    from test.agent_test import _blur_client
    mid = await _answer(repo)
    token = client.post("/shares", json={"message_id": mid}, headers=ME).json()["token"]
    blur, seen = _blur_client({
        "/api/agent/jobs/j1": (200, {"files": [{"id": "f1", "status": "needs_review"}]}),
        "/api/agent/jobs/j1/files/f1/preview": (200, b"\xff\xd8jpeg"),
    })
    app.state.blur_client = blur
    try:
        res = client.get(f"/api/s/{token}/images/2")  # 로그인 헤더 없음
        assert res.status_code == 200 and res.content == b"\xff\xd8jpeg"
        assert res.headers["x-review-status"] == "needs_review"  # 화면이 "확인 전"을 표시한다
        assert res.headers["cache-control"] == "no-store" and "noindex" in res.headers["x-robots-tag"]
        assert seen and all(r.headers["X-Agent-User"] == "me@x" for r in seen)  # 링크 만든 사람 자격

        # 사진이 아닌 블록, 없는 순번, 끊긴 링크는 blur에 묻지 않고 404
        n = len(seen)
        assert client.get(f"/api/s/{token}/images/0").status_code == 404
        assert client.get(f"/api/s/{token}/images/9").status_code == 404
        assert client.get(f"/api/s/{token}/images/-1").status_code == 404
        client.delete(f"/shares/{token}", headers=ME)
        assert client.get(f"/api/s/{token}/images/2").status_code == 404
        assert len(seen) == n
    finally:
        app.state.blur_client = None


@pytest.mark.asyncio
async def test_shared_image_after_blur_expired(client, repo):
    from test.agent_test import _blur_client
    mid = await _answer(repo)
    token = client.post("/shares", json={"message_id": mid}, headers=ME).json()["token"]
    app.state.blur_client, _ = _blur_client({"/api/agent/jobs/j1": (404, {"detail": "없음"})})
    try:
        res = client.get(f"/api/s/{token}/images/2")
        assert res.status_code == 404 and "24시간" in res.json()["detail"]
        assert client.get(f"/api/s/{token}").status_code == 200  # 글과 차트는 그대로 보인다
    finally:
        app.state.blur_client = None
