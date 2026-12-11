"""앱 도구 테스트. httpx.MockTransport로 Keycloak과 각 앱을 흉내 낸다."""
import json

import httpx
import psycopg
import pytest

from app.agent.tools import Attachment, ToolContext
from app.config import Settings
from app.main import build_registry
from app.tools.app_client import AppClient
from app.tools.blur import make_blur_tool
from app.tools.climate import make_climate_tool
from app.tools.receipt import make_receipt_tool
from app.tools.receipt_query import MAX_ROWS, make_receipt_query_tool
from app.tools.service_token import ServiceTokenProvider

USER = "me@example.com"
PHOTO = Attachment(filename="a.jpg", content_type="image/jpeg", data=b"\xff\xd8jpeg")


class FakeApps:
    """Keycloak 토큰 엔드포인트 + 경로별 응답. 받은 요청을 기록한다."""

    def __init__(self, routes, token_expires_in=300):
        self.routes = routes
        self.requests: list[httpx.Request] = []
        self.token_calls = 0
        self.token_expires_in = token_expires_in

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            self.token_calls += 1
            return httpx.Response(200, json={"access_token": f"tok{self.token_calls}",
                                             "expires_in": self.token_expires_in})
        self.requests.append(request)
        status, body = self.routes[(request.method, request.url.path)]
        return httpx.Response(status, json=body)


def _client(apps, clock=None):
    http = httpx.AsyncClient(transport=httpx.MockTransport(apps))
    kwargs = {"clock": clock} if clock else {}
    tokens = ServiceTokenProvider(http, "https://kc/token", "dev-agent", "secret", **kwargs)
    return AppClient(http, tokens, "http://app.svc/", "앱")


# ---- 서비스 토큰 ----------------------------------------------------------

@pytest.mark.asyncio
async def test_token_is_cached_until_near_expiry():
    now = [0.0]
    apps = FakeApps({("GET", "/x"): (200, {})}, token_expires_in=300)
    client = _client(apps, clock=lambda: now[0])

    await client.request("GET", "/x")
    await client.request("GET", "/x")
    assert apps.token_calls == 1

    now[0] = 280.0  # 만료 30초 전 안쪽이면 새로 받는다
    await client.request("GET", "/x")
    assert apps.token_calls == 2
    assert apps.requests[-1].headers["Authorization"] == "Bearer tok2"


# ---- blur ----------------------------------------------------------------

@pytest.mark.asyncio
async def test_blur_creates_job_and_returns_review_link():
    apps = FakeApps({("POST", "/api/agent/jobs"): (201, {
        "jobId": "j1", "reviewUrl": "https://blur/jobs/j1",
        "files": [{"id": "f1", "name": "a.jpg"}], "rejected": [],
    })})
    tool = make_blur_tool(_client(apps))

    result = await tool.run({}, ToolContext(user_email=USER, attachments=[PHOTO]))

    req = apps.requests[0]
    assert req.headers["X-Agent-User"] == USER
    assert req.headers["Authorization"] == "Bearer tok1"
    assert b'name="file"; filename="a.jpg"' in req.content
    assert result.blocks[0] == {"type": "link", "title": "얼굴 가리기 확인 화면", "url": "https://blur/jobs/j1",
                                "description": "자동 검출까지 했어요. 확인 화면에서 확인하고 받아 가세요."}
    assert result.for_llm == {"created": True, "accepted": 1, "rejected": 0}


@pytest.mark.asyncio
async def test_blur_names_file_without_extension_from_mime():
    apps = FakeApps({("POST", "/api/agent/jobs"): (201, {"reviewUrl": "u", "files": [], "rejected": []})})
    noname = Attachment(filename="blob", content_type="image/png", data=b"\x89PNG")

    await make_blur_tool(_client(apps)).run({}, ToolContext(user_email=USER, attachments=[noname]))

    assert b'filename="image1.png"' in apps.requests[0].content


@pytest.mark.asyncio
async def test_blur_without_attachment_does_not_call_app():
    apps = FakeApps({})
    result = await make_blur_tool(_client(apps)).run({}, ToolContext(user_email=USER))
    assert "error" in result.for_llm
    assert apps.requests == []


@pytest.mark.asyncio
async def test_blur_app_error_detail_goes_to_llm():
    apps = FakeApps({("POST", "/api/agent/jobs"): (415, {"detail": "지원하지 않는 형식이에요"})})
    result = await make_blur_tool(_client(apps)).run({}, ToolContext(user_email=USER, attachments=[PHOTO]))
    assert result.for_llm == {"error": "지원하지 않는 형식이에요"}


# ---- receipt -------------------------------------------------------------

RECEIPT_BODY = {
    "receiptId": "r1", "reviewUrl": "https://receipt/r1", "status": "needs_review",
    "result": {"store": "가게", "date": "2026-12-10", "time": "12:00", "total": 5000,
               "items": [{"name": "커피", "qty": 1, "unit_price": 5000, "amount": 5000}]},
}


@pytest.mark.asyncio
async def test_receipt_ocr_result_goes_to_blocks_not_llm():
    apps = FakeApps({("POST", "/api/agent/receipts"): (201, RECEIPT_BODY)})
    result = await make_receipt_tool(_client(apps)).run({}, ToolContext(user_email=USER, attachments=[PHOTO, PHOTO]))

    assert len(apps.requests) == 2  # 한 장씩 보낸다
    assert result.for_llm == {"registered": 2, "failed": []}
    assert "가게" not in json.dumps(result.for_llm, ensure_ascii=False)  # 원칙 3
    assert result.blocks[0]["title"] == "확인 전 자동 결과"
    assert result.blocks[0]["rows"] == [["가게", "2026-12-10", "12:00", 5000]]
    assert result.blocks[2]["url"] == "https://receipt/r1"


@pytest.mark.asyncio
async def test_receipt_failure_hides_filename_from_llm():
    apps = FakeApps({("POST", "/api/agent/receipts"): (422, {"detail": "사진을 읽지 못했어요"})})
    secret_name = Attachment(filename="홍길동_병원.jpg", content_type="image/jpeg", data=b"x")

    result = await make_receipt_tool(_client(apps)).run({}, ToolContext(user_email=USER, attachments=[secret_name]))

    assert result.for_llm == {"registered": 0, "failed": ["1번째 사진: 사진을 읽지 못했어요"]}


# ---- climate -------------------------------------------------------------

SERIES_BODY = {
    "from": "2026-12-10T00:00:00+09:00", "to": "2026-12-11T00:00:00+09:00", "bucket": "4m",
    "sensors": [
        {"id": "m1", "name": "거실", "location": "거실",
         "points": [{"t": "2026-12-10T00:02:00+09:00", "temp": 22.4, "humidity": 58.3}]},
        {"name": "침실", "location": "침실", "points": []},
    ],
    "outdoor": [{"t": "2026-12-10T00:00:00+09:00", "temp": 1.8, "humidity": 71.0}],
    "viewUrl": "https://climate/?r=24h",
}


@pytest.mark.asyncio
async def test_climate_series_points_go_to_charts_not_llm():
    apps = FakeApps({("GET", "/api/agent/series"): (200, SERIES_BODY)})
    result = await make_climate_tool(_client(apps)).run(
        {"kind": "series", "range": "24h", "rooms": ["거실", "침실"]}, ToolContext(user_email=USER))

    req = apps.requests[0]
    assert "X-Agent-User" not in req.headers  # 집 공용 데이터
    assert dict(req.url.params) == {"r": "24h", "sensors": "거실,침실"}
    temp, humid = result.blocks
    assert (temp["title"], temp["unit"], humid["unit"]) == ("온도", "°C", "%")
    assert temp["series"][0]["points"] == [{"t": "2026-12-10T00:02:00+09:00", "v": 22.4}]
    assert temp["series"][-1]["style"] == "dashed"  # 바깥
    assert humid["series"][0]["points"][0]["v"] == 58.3
    assert result.for_llm["roomsWithoutData"] == ["침실"]
    assert "points" not in json.dumps(result.for_llm)


@pytest.mark.asyncio
async def test_climate_series_from_overrides_range():
    apps = FakeApps({("GET", "/api/agent/series"): (200, SERIES_BODY)})
    await make_climate_tool(_client(apps)).run(
        {"kind": "series", "range": "24h", "from": "2026-12-01", "to": "2026-12-07"}, ToolContext())
    assert dict(apps.requests[0].url.params) == {"from": "2026-12-01", "to": "2026-12-07"}


@pytest.mark.asyncio
async def test_climate_now_gives_values_to_llm_and_table():
    body = {"rooms": {"거실": {"temperature": 22.4, "humidity": 58.0, "dewPoint": 13.7}},
            "condensation": {"margin": 3.1, "risk": "watch"}, "viewUrl": "https://climate/"}
    apps = FakeApps({("GET", "/api/agent/now"): (200, body)})
    result = await make_climate_tool(_client(apps)).run({"kind": "now"}, ToolContext())

    assert result.for_llm["condensation"]["risk"] == "watch"
    assert "viewUrl" not in result.for_llm
    assert result.blocks[0]["rows"] == [["거실", 22.4, 58.0, 13.7]]


@pytest.mark.asyncio
async def test_climate_summary_clamps_hours():
    apps = FakeApps({("GET", "/api/agent/summary"): (200, {"rooms": {}, "viewUrl": "u"})})
    await make_climate_tool(_client(apps)).run({"kind": "summary", "hours": 9999}, ToolContext())
    assert apps.requests[0].url.params["hours"] == "720"


# ---- receipt_query -------------------------------------------------------

class FakeRunner:
    def __init__(self, columns=("store", "sum"), rows=(("가게", 5000),), error=None):
        self.columns, self.rows, self.error = list(columns), list(rows), error
        self.calls = []

    async def __call__(self, email, select):
        self.calls.append((email, select))
        if self.error:
            raise self.error
        return self.columns, self.rows


@pytest.mark.asyncio
async def test_receipt_query_rows_go_to_table_not_llm():
    runner = FakeRunner()
    result = await make_receipt_query_tool(runner).run(
        {"sql": "SELECT store, sum(total) FROM my_receipts GROUP BY store;"}, ToolContext(user_email=USER))

    assert runner.calls == [(USER, "SELECT store, sum(total) FROM my_receipts GROUP BY store")]
    assert result.for_llm == {"rowCount": 1, "columns": ["store", "sum"], "truncated": False}
    assert result.blocks[0]["rows"] == [["가게", 5000]]


@pytest.mark.asyncio
async def test_receipt_query_rejects_unsafe_sql_without_running():
    runner = FakeRunner()
    result = await make_receipt_query_tool(runner).run(
        {"sql": "SELECT set_config('app.email','x',false)"}, ToolContext(user_email=USER))
    assert runner.calls == []
    assert "set_config" in result.for_llm["error"]


@pytest.mark.asyncio
async def test_receipt_query_needs_user():
    runner = FakeRunner()
    result = await make_receipt_query_tool(runner).run({"sql": "SELECT 1 FROM my_receipts"}, ToolContext())
    assert runner.calls == [] and "error" in result.for_llm


@pytest.mark.asyncio
async def test_receipt_query_truncates_rows():
    runner = FakeRunner(columns=["n"], rows=[(i,) for i in range(MAX_ROWS + 5)])
    result = await make_receipt_query_tool(runner).run({"sql": "SELECT id FROM my_receipts"}, ToolContext(user_email=USER))
    assert result.for_llm["truncated"] is True
    assert len(result.blocks[0]["rows"]) == MAX_ROWS


@pytest.mark.asyncio
async def test_receipt_query_db_error_goes_to_llm():
    runner = FakeRunner(error=psycopg.errors.UndefinedColumn("column \"amount\" does not exist"))
    result = await make_receipt_query_tool(runner).run({"sql": "SELECT amount FROM my_receipts"}, ToolContext(user_email=USER))
    assert result.for_llm["error"].startswith("SQL 실행에 실패했어요")


# ---- 등록 ----------------------------------------------------------------

def test_registry_registers_only_configured_tools():
    http = httpx.AsyncClient()
    none = build_registry(Settings(_env_file=None, agent_client_secret=None, blur_url="http://b",
                                   receipts_dsn=None), http)
    assert none.names() == []  # secret이 없으면 앱 도구를 부를 수 없다

    some = build_registry(Settings(_env_file=None, agent_client_secret="s", blur_url="http://b",
                                   climate_url="http://c", receipts_dsn="postgresql://x"), http)
    assert some.names() == ["blur", "climate", "receipt_query"]
