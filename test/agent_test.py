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
