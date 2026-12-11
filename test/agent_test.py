def test_agent_endpoint_returns_response_shape(client):
    response = client.post("/agent", data={"question": "안녕?"})
    assert response.status_code == 200
    body = response.json()
    assert {k: body[k] for k in ("answer", "blocks", "used_tools")} == {"answer": "안녕하세요", "blocks": [], "used_tools": []}
    assert body["conversation_id"]


def test_agent_endpoint_passes_image_count_and_email(client, fake_llm):
    response = client.post(
        "/agent",
        data={"question": "가려줘"},
        files=[("files", ("a.jpg", b"\xff\xd8", "image/jpeg")), ("files", ("b.png", b"\x89PNG", "image/png"))],
        headers={"X-Forwarded-Email": "u@example.com"},
    )
    assert response.status_code == 200
    assert fake_llm.session.user_messages == ["가려줘\n\n[첨부 이미지 2장]"]


def test_agent_endpoint_rejects_non_image(client):
    response = client.post(
        "/agent",
        data={"question": "이거 봐"},
        files=[("files", ("a.txt", b"hello", "text/plain"))],
    )
    assert response.status_code == 415


def test_commands_endpoint_lists_commands(client):
    body = client.get("/commands").json()
    names = [c["name"] for c in body]
    assert names[:4] == ["/모자이크", "/영수증", "/온습도", "/조회"]
    assert all(c["enabled"] is False for c in body[:4])  # 테스트 클라이언트에는 도구가 없다


def test_conversation_api_is_scoped_to_owner(client):
    me = {"X-Forwarded-Email": "me@x"}
    other = {"X-Forwarded-Email": "other@x"}
    conv_id = client.post("/agent", data={"question": "안녕?"}, headers=me).json()["conversation_id"]

    listed = client.get("/conversations", headers=me).json()
    assert [c["id"] for c in listed] == [conv_id] and listed[0]["title"] == "안녕?"
    body = client.get(f"/conversations/{conv_id}", headers=me).json()
    assert [m["role"] for m in body["messages"]] == ["user", "agent"]

    # 남의 대화: 목록에 없고, 열기와 지우기는 404
    assert client.get("/conversations", headers=other).json() == []
    assert client.get(f"/conversations/{conv_id}", headers=other).status_code == 404
    assert client.delete(f"/conversations/{conv_id}", headers=other).status_code == 404

    assert client.delete(f"/conversations/{conv_id}", headers=me).status_code == 204
    assert client.get("/conversations", headers=me).json() == []


def _blur_client(routes):
    import httpx
    from app.tools.app_client import AppClient
    from app.tools.service_token import ServiceTokenProvider
    seen = []

    def handler(request):
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        seen.append(request)
        status, body = routes[request.url.path]
        if isinstance(body, bytes):
            return httpx.Response(status, content=body, headers={"content-type": "image/jpeg"})
        return httpx.Response(status, json=body)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AppClient(http, ServiceTokenProvider(http, "https://kc/token", "a", "s"), "http://blur", "blur"), seen


def test_blur_preview_streams_image_to_owner_without_cache(client):
    from app.main import app
    blur, seen = _blur_client({
        "/api/agent/jobs/j1": (200, {"files": [{"id": "f1", "status": "reviewed"}]}),
        "/api/agent/jobs/j1/files/f1/preview": (200, b"\xff\xd8jpeg"),
    })
    app.state.blur_client = blur
    try:
        res = client.get("/blur/jobs/j1/files/f1/preview", headers={"X-Forwarded-Email": "me@x"})
        assert res.status_code == 200 and res.content == b"\xff\xd8jpeg"
        assert res.headers["cache-control"] == "no-store"
        assert res.headers["x-review-status"] == "reviewed"
        assert all(r.headers["X-Agent-User"] == "me@x" for r in seen)  # blur가 본인 것인지 확인한다

        assert client.get("/blur/jobs/j1/files/f1/preview").status_code == 404  # 로그인 정보 없음
        assert client.get("/blur/jobs/..%2Fx/files/f1/preview", headers={"X-Forwarded-Email": "me@x"}).status_code == 404
    finally:
        app.state.blur_client = None


def test_blur_preview_expired_and_pending(client):
    from app.main import app
    blur, _ = _blur_client({"/api/agent/jobs/gone": (404, {"detail": "없음"}),
                            "/api/agent/jobs/j2": (200, {"files": [{"id": "f1", "status": "detecting"}]}),
                            "/api/agent/jobs/j2/files/f1/preview": (409, {"detail": "검출 전"}),
                            "/api/agent/jobs/j3": (200, {"files": [{"id": "f1", "status": "needs_review"}]}),
                            "/api/agent/jobs/j3/files/f1/preview": (409, {"detail": "원본이 없어요. 다시 올려 주세요"})})
    app.state.blur_client = blur
    try:
        me = {"X-Forwarded-Email": "me@x"}
        expired = client.get("/blur/jobs/gone/files/f1/preview", headers=me)
        assert expired.status_code == 404 and "만료" in expired.json()["detail"]
        pending = client.get("/blur/jobs/j2/files/f1/preview", headers=me)
        assert pending.status_code == 409
        assert pending.json() == {"detail": "검출 전", "pending": True}  # blur 문구 그대로, 처리 중 표시
        lost = client.get("/blur/jobs/j3/files/f1/preview", headers=me)
        assert lost.json() == {"detail": "원본이 없어요. 다시 올려 주세요", "pending": False}
    finally:
        app.state.blur_client = None
