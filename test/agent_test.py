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
    assert names[:4] == ["/가리기", "/영수증", "/온습도", "/조회"]
    assert all(c["enabled"] is False for c in body[:4])  # 테스트 클라이언트에는 도구가 없다
