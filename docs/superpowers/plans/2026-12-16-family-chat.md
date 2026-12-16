# 사람끼리 채팅 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 하모하모에 가족끼리 1:1로 대화하는 방을 넣는다. 방에서 `/가계부`, `/온습도`, `/조회`를 치면 결과가 방에 올라가 모두가 본다.

**Architecture:** 기존 FastAPI 앱 안에 `app/rooms/` 패키지(저장소, 서비스, API)를 새로 둔다. 테이블은 지금 쓰는 `devagent` DB에 앱 시작 때 만든다. 명령어는 기존 `app/agent/commands.py` 실행기를 LLM 없이 재사용한다. 가족 데이터 도구는 `ToolRegistry.run` 한 곳에서 `app/family.py`로 검사한다. 화면은 사이드바 탭과 `RoomView` 컴포넌트를 더하고, 열린 방만 3초마다 받아 온다.

**Tech Stack:** Python 3.12, FastAPI, psycopg 3(async), pytest/pytest-asyncio, React 18, Vite, `node --test`

**Spec:** `docs/superpowers/specs/2026-12-16-family-chat-design.md`

## Global Constraints

- 주인은 `X-Forwarded-Email`이다. 방 API는 없으면 401 `"로그인이 필요해요"`. 내가 참여자가 아닌 방은 404 `"대화방을 찾을 수 없어요"`.
- 방 메시지는 AI 대화 테이블(`conversations`, `messages`)과 LLM 상태에 절대 들어가지 않는다. 방에서는 LLM을 부르지 않는다.
- 방에서 허용하는 명령어: `가계부`, `온습도`, `조회`(별칭 포함)와 `/도움말`. 막는 명령어 안내 문구: `"이 명령어는 하모하모 대화에서만 써요."`
- 가족 데이터 도구: `card_payments`, `climate`, `receipt_query`. 가족이 아니면 방에서는 `"이 방에서는 가족 데이터를 볼 수 없어요."`, AI 대화에서는 `"가족만 볼 수 있는 데이터예요."`. 지금 `is_family`는 늘 `True`.
- 사람 목록은 하모하모 방 API를 한 번이라도 부른 사람(나 제외). 표시 이름은 email의 `@` 앞부분.
- 글은 앞뒤 공백을 지운 뒤 1~2000자. 처음 불러오기는 최근 100개. 받아 오기 주기 3000ms, `document.hidden`이면 건너뛴다.
- 저장소: `CHAT_DB_DSN`이 있으면 Postgres(`app/rooms/store_pg.py`), 없으면 메모리. Postgres 테스트는 `TEST_PG_DSN`이 있을 때만 돈다(기존 `test/test_conversations_pg.py`와 같은 방식).
- gitops 작업은 이미지 배포 요청 하나뿐이다(DB, Secret 변경 없음).

## Review Focus

1. 명령어 실행(몇 초)이 도는 동안 상대가 보낸 글이 받아 오기에서 빠지면 안 된다. 보낸 글 저장과 결과 저장을 **각각 따로 커밋**하고, 명령어 실행 중에 트랜잭션을 잡고 있지 않는다. (Task 2 `test_add_commits_each_message`, Task 4 `test_other_member_message_lands_while_command_runs`)
2. 보낸 사람 화면은 POST 응답과 받아 오기로 같은 메시지를 두 번 받는다. id로 중복을 없애고 id 순서로 보여야 한다. (Task 5 `mergeMessages`)
3. 두 사람이 동시에 서로의 방을 열어도 방은 하나다. (Task 2 `test_open_pair_is_one_room_both_ways`, pg는 `ON CONFLICT`)
4. 남의 방 id로 읽기와 보내기를 하면 404이고, 어떤 메시지도 저장되지 않는다. (Task 4 `test_non_member_gets_404_and_nothing_saved`)
5. 나 자신이나 목록에 없는 email로 방을 열면 404이고, 빈 글이나 2000자 초과는 400이다. (Task 4 `test_open_room_rejects_self_and_unknown`, `test_send_rejects_empty_and_too_long`)

---

### Task 1: 가족 관문

**Files:**
- Create: `app/family.py`
- Modify: `app/agent/tools.py` (`ToolContext`에 `audience` 추가, `ToolRegistry.run`에 관문)
- Test: `test/test_family.py`

**Interfaces:**
- Produces: `app.family.FAMILY_TOOLS: frozenset[str]` = `{"card_payments", "climate", "receipt_query"}`
- Produces: `app.family.is_family(email: str | None) -> bool` (지금은 늘 `True`. 처제가 오는 날 바꿀 유일한 곳이라는 주석)
- Produces: `app.family.may_see_family_data(user_email: str | None, audience: tuple[str, ...]) -> bool`: `audience`가 비었으면 `(user_email,)`로 본다. 모두 `is_family`여야 참. (`app.family`는 `app.agent.tools`를 import하지 않는다)
- Produces: `ToolContext.audience: tuple[str, ...] = ()`: 결과를 보게 될 사람들. AI 대화는 비워 둔다. 방은 참여자 전원.

- [ ] **Step 1: 실패하는 테스트 쓰기** (`test/test_family.py`)

```python
@pytest.mark.asyncio
async def test_family_tool_blocked_when_someone_in_audience_is_not_family(monkeypatch):
    monkeypatch.setattr(family, "is_family", lambda e: e != "sister@x")
    calls = []
    registry = ToolRegistry([_spy("card_payments", calls), _spy("blur", calls)])

    room = await registry.run("card_payments", {}, ToolContext("me@x", audience=("me@x", "sister@x")))
    alone = await registry.run("card_payments", {}, ToolContext("sister@x"))
    other_tool = await registry.run("blur", {}, ToolContext("sister@x"))

    assert room.for_llm == {"error": "이 방에서는 가족 데이터를 볼 수 없어요."}
    assert alone.for_llm == {"error": "가족만 볼 수 있는 데이터예요."}
    assert calls == ["blur"]  # 가족 도구는 실행되지 않았다
    assert other_tool.for_llm == {}

@pytest.mark.asyncio
async def test_everyone_is_family_for_now():
    calls = []
    registry = ToolRegistry([_spy("climate", calls)])
    await registry.run("climate", {}, ToolContext(None))
    await registry.run("climate", {}, ToolContext("a@x", audience=("a@x", "b@x")))
    assert calls == ["climate", "climate"]
```
(`_spy(name, calls)`는 호출되면 `calls.append(name)` 하고 `ToolResult(for_llm={})`를 돌려주는 `Tool`. 테스트 파일 안에 둔다)

- [ ] **Step 2: 실패 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_family.py -q` / Expected: FAIL (`app.family` 없음)
- [ ] **Step 3: `app/family.py`와 관문 구현.** `ToolRegistry.run`이 도구를 찾은 뒤 `name in FAMILY_TOOLS and not family.may_see_family_data(ctx.user_email, ctx.audience)`면 위 문구로 `ToolResult(for_llm={"error": ...})`를 돌려준다. 문구는 `ctx.audience`가 있으면 방 문구, 없으면 AI 대화 문구. `is_family`는 테스트가 monkeypatch할 수 있게 모듈 속성으로 부른다(`family.is_family(...)`).
- [ ] **Step 4: 통과 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_family.py test/test_commands.py test/test_card_payments.py test/test_service.py test/test_app_tools.py -q` / Expected: 모두 PASS
- [ ] **Step 5: Commit** — `git add app/family.py app/agent/tools.py test/test_family.py && git commit -m "feat(가족): 가족 데이터 도구는 한 곳에서 가족인지 확인"`

---

### Task 2: 방 저장소 (메모리 + Postgres)

**Files:**
- Create: `app/rooms/__init__.py`, `app/rooms/store.py` (모델, Protocol, 메모리 구현), `app/rooms/store_pg.py`
- Test: `test/test_room_store.py` (메모리), `test/test_room_store_pg.py` (`TEST_PG_DSN` 없으면 skip)

**Interfaces:**
- Produces (`app/rooms/store.py`):

```python
@dataclass
class RoomMessage:
    room_id: str
    sender: str | None              # 보낸 사람 email. 하모하모 결과면 None
    content: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    used_tools: list[str] = field(default_factory=list)
    ran_by: str | None = None       # 하모하모 결과일 때 명령어를 친 사람
    id: int | None = None
    created_at: dt.datetime | None = None

class RoomStore(Protocol):
    async def touch_user(self, email: str) -> None: ...          # chat_users에 넣거나 last_seen 갱신
    async def people(self, me: str) -> list[dict[str, Any]]: ... # [{email, room_id|None, last: {content, created_at}|None}], 나 제외, 최근 메시지 순 → 이름 순
    async def open_pair(self, me: str, other: str) -> str | None: ...  # 1:1 방 id. other가 나거나 chat_users에 없으면 None
    async def members(self, room_id: str) -> list[str] | None: ...     # 방이 없으면 None
    async def add(self, msg: RoomMessage) -> RoomMessage: ...          # id, created_at을 채워 돌려준다. 호출마다 따로 커밋
    async def messages(self, room_id: str, after: int | None, limit: int = 100) -> list[RoomMessage]: ...
        # after가 None이면 최근 limit개, 있으면 id > after인 것 limit개. 늘 id 오름차순
```
- `MemoryRoomStore()`, `PostgresRoomStore(dsn: str)` + `async def migrate(self) -> None`
- 방 id는 `app.agent.conversations.new_id()`를 쓴다. 1:1 방은 `pair_key = "\n".join(sorted([me, other]))`로 하나만 둔다.

**테이블 (store_pg.py `SCHEMA`, `CREATE ... IF NOT EXISTS`):**
- `chat_users(email text PK, first_seen timestamptz default now(), last_seen timestamptz default now())`
- `rooms(id text PK, pair_key text UNIQUE NULL, created_at timestamptz default now())` — 나중의 가족방은 `pair_key`가 NULL
- `room_members(room_id text REFERENCES rooms ON DELETE CASCADE, email text, PRIMARY KEY (room_id, email))`
- `room_messages(id bigserial PK, room_id text REFERENCES rooms ON DELETE CASCADE, sender text NULL, content text, blocks jsonb default '[]', used_tools jsonb default '[]', ran_by text NULL, created_at timestamptz default now())` + `INDEX (room_id, id)`

- [ ] **Step 1: 메모리 저장소 테스트 쓰기** (`test/test_room_store.py`, 같은 테스트를 pg 파일에서 재사용할 수 있게 `async def check_*(store)` 함수로 쓰고 메모리용 `test_*`가 부른다)
  - `test_open_pair_is_one_room_both_ways`: a, b `touch_user` → `open_pair("a@x","b@x") == open_pair("b@x","a@x")`, `members(id)`는 `["a@x","b@x"]`(정렬)
  - `test_open_pair_rejects_self_and_unknown`: `open_pair("a@x","a@x") is None`, `open_pair("a@x","nobody@x") is None`
  - `test_messages_after_and_latest`: 메시지 105개 add → `messages(id, None)`은 길이 100, 첫 id가 6번째 것. `messages(id, after=ids[102])`는 마지막 2개
  - `test_people_excludes_me_and_shows_last_message`: a, b, c touch, a–b 방에 "안녕" → `people("a@x")` == `[{"email":"b@x","room_id":rid,"last":{"content":"안녕",...}}, {"email":"c@x","room_id":None,"last":None}]` (created_at은 비교에서 뺀다)
  - `test_add_commits_each_message` (pg에서만 의미): add 직후 **다른 연결**로 `messages`를 부르면 바로 보인다
- [ ] **Step 2: 실패 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_room_store.py -q` / Expected: FAIL (import 에러)
- [ ] **Step 3: `MemoryRoomStore` 구현.** 반환값은 복사본(기존 `MemoryConversationRepo`처럼 호출 쪽이 고쳐도 저장값이 안 바뀌게)
- [ ] **Step 4: 통과 확인** — 같은 명령 / Expected: PASS
- [ ] **Step 5: `PostgresRoomStore` 구현과 pg 테스트.** `open_pair`는 한 트랜잭션에서 `INSERT INTO rooms ... ON CONFLICT (pair_key) DO NOTHING` 뒤 `SELECT id FROM rooms WHERE pair_key = ...`, members는 `ON CONFLICT DO NOTHING`. `add`는 `INSERT ... RETURNING id, created_at`을 자기 연결에서 바로 커밋. 연결 방식은 `PostgresConversationRepo`(요청마다 연결, `dict_row`)를 따른다. `test/test_room_store_pg.py`는 각 테스트 앞에서 네 테이블을 `TRUNCATE ... CASCADE`하고 `check_*`를 부른다.
- [ ] **Step 6: 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_room_store.py test/test_room_store_pg.py -q` / Expected: 메모리 PASS, pg는 `TEST_PG_DSN` 없으면 SKIP (Docker가 켜져 있으면 `TEST_PG_DSN`으로 한 번 돌려 PASS 확인)
- [ ] **Step 7: Commit** — `git commit -m "feat(방): 사람끼리 대화 저장소(메모리, Postgres)"`

---

### Task 3: 방에서의 명령어

**Files:**
- Modify: `app/agent/commands.py`, `app/api/agent.py` (`/commands`에 `room` 필드)
- Test: `test/test_room_commands.py`

**Interfaces:**
- Consumes: Task 1 `ToolContext.audience`
- Produces: `commands.ROOM_COMMANDS: frozenset[str] = {"가계부", "온습도", "조회"}` (대표 이름)
- Produces: `async def run_room_command(text: str, ctx: ToolContext, registry: ToolRegistry) -> tuple[str, ToolResult]`
  - `/`, `/도움말`, `/help`, `/?` → `("help", 방 도움말)`: 첫 줄 `"이 방에서 쓸 수 있는 명령어예요. 결과는 방의 모두가 봐요."`, 그 아래 `ROOM_COMMANDS`의 usage/description만
  - 있는 명령어지만 `ROOM_COMMANDS` 밖(`/모자이크`, `/가리기`, `/영수증`…) → `("blocked", reply="이 명령어는 하모하모 대화에서만 써요.")`
  - 없는 명령어 → `("unknown", reply=f"/{name} 명령어는 없어요.\n\n" + 방 도움말)`
  - 나머지 → `run_command(text, ctx, registry)` 결과 그대로
- Produces: `GET /commands` 각 항목에 `"room": bool` (`/도움말`은 `True`)

- [ ] **Step 1: 테스트 쓰기**
  - `test_room_runs_allowed_command_with_audience`: spy `card_payments` → `run_room_command("/가계부 이번달", ToolContext("me@x", audience=("me@x","w@x")), reg)` → tool `"card_payments"`, spy가 받은 ctx의 `audience == ("me@x","w@x")`, args `{"period": "month"}`
  - `test_room_blocks_photo_commands`: `/모자이크`, `/가리기`, `/영수증` 모두 `("blocked", reply == "이 명령어는 하모하모 대화에서만 써요.")`, spy blur/receipt 호출 0
  - `test_room_help_lists_only_room_commands`: `/도움말` reply에 `/가계부`, `/온습도`, `/조회`는 있고 `/모자이크`, `/영수증`은 없다
  - `test_room_unknown_command`: `/없는거` → `"unknown"`, reply가 `"/없는거 명령어는 없어요."`로 시작
  - `test_commands_endpoint_marks_room_commands` (TestClient, `test/test_shares.py`처럼 `get_agent_service` override): `/가계부`, `/온습도`, `/조회`, `/도움말`은 `room: True`, `/모자이크`, `/영수증`은 `False`
- [ ] **Step 2: 실패 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_room_commands.py -q` / Expected: FAIL
- [ ] **Step 3: 구현.** `help_text`를 `help_text(registry, only: frozenset[str] | None = None, header: str = <지금 첫 줄>)`로 넓혀 재사용한다.
- [ ] **Step 4: 통과 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_room_commands.py test/test_commands.py -q` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -m "feat(방): 방에서 쓸 수 있는 명령어와 방 도움말"`

---

### Task 4: 방 서비스와 API

**Files:**
- Create: `app/rooms/service.py`, `app/api/rooms.py`
- Modify: `app/deps.py` (`get_room_service`), `app/main.py` (레지스트리를 한 번 만들어 두 서비스가 같이 쓰기, `build_room_store`, 라우터 등록)
- Test: `test/test_rooms_api.py`

**Interfaces:**
- Consumes: Task 2 `RoomStore`, `RoomMessage`; Task 3 `run_room_command`
- Produces: `RoomService(store: RoomStore, registry: ToolRegistry)`
  - `async def people(self, me: str) -> list[dict]`
  - `async def open(self, me: str, other: str) -> str | None`
  - `async def messages(self, room_id: str, me: str, after: int | None) -> list[RoomMessage] | None` (참여자가 아니면 None)
  - `async def send(self, room_id: str, me: str, text: str) -> list[RoomMessage] | None`: 참여자가 아니면 None(아무것도 저장 안 함). 보낸 글을 **먼저** `add`. `/`로 시작하면 `run_room_command(text, ToolContext(me, audience=tuple(members)), registry)`를 돌리고 결과를 `RoomMessage(sender=None, content=result.reply or "", blocks=result.blocks, used_tools=[tool] if tool not in {"help","unknown","blocked"} else [], ran_by=me)`로 `add`. 새로 저장한 메시지들을 돌려준다.
- Produces: `app.deps.get_room_service(request) -> RoomService` (`request.app.state.room_service`)
- Produces (HTTP, 모두 `current_user` 의존성으로 `X-Forwarded-Email`을 받고 `store.touch_user`를 부른다):
  - `GET /people` → `[{email, name, room_id, last}]` (`name` = email `@` 앞)
  - `POST /rooms` body `{"with": email}` → `{"id": room_id}` / 나·모르는 사람 404 `"대화할 사람을 찾을 수 없어요"`
  - `GET /rooms/{id}/messages?after=<int>` → `{"id", "members": [email…], "messages": [msg…]}`
  - `POST /rooms/{id}/messages` body `{"text": str}` → `{"messages": [msg…]}`; 공백 제거 뒤 비었거나 2000자 초과면 400 `"글은 1~2000자로 써 주세요"`
  - `msg` 모양: `{id, sender, sender_name, mine, content, blocks, used_tools, ran_by, ran_by_name, created_at}`. `mine = sender == 요청한 사람`. 하모하모 결과는 `sender`가 null.
- `main.py`: `CHAT_DB_DSN`이 있으면 `PostgresRoomStore(dsn)` + `await migrate()`, 없으면 `MemoryRoomStore()`. `app.state.room_service = RoomService(store, registry)`; `AgentService`와 같은 `registry` 객체를 쓴다.

- [ ] **Step 1: 테스트 쓰기** (`test/test_shares.py`의 `client` 픽스처처럼 `app.dependency_overrides[get_room_service]`로 메모리 저장소 서비스를 끼운다. 레지스트리에는 spy `card_payments`가 `ToolResult(for_llm={}, blocks=[TABLE], reply="최근 7일 카드 결제 1건")`을 돌려준다)
  - `test_people_lists_others_after_they_visit`: W가 `GET /people` 한 번 → ME의 `GET /people` == `[{"email":"w@x","name":"w","room_id":None,"last":None}]`
  - `test_open_room_rejects_self_and_unknown`: `POST /rooms {"with":"me@x"}` 404, `{"with":"nobody@x"}` 404, 헤더 없으면 401
  - `test_text_goes_to_other_member`: ME가 방을 열고 "저녁 뭐 먹어?" → W의 `GET /rooms/{id}/messages`에 `mine: False, sender_name: "me"`로 보이고, AI 대화 저장소(`MemoryConversationRepo`)에는 아무것도 없다
  - `test_command_result_is_shared`: ME가 `/가계부` → 응답 `messages` 2개(`/가계부`, 결과). 결과는 `sender None, ran_by "me@x", used_tools ["card_payments"], blocks [TABLE]`. spy가 받은 ctx `audience == ("me@x","w@x")`. W가 `after=None`으로 받으면 같은 2개
  - `test_blocked_command_is_saved_with_notice`: `/모자이크` → 2개 저장, 결과 content `"이 명령어는 하모하모 대화에서만 써요."`
  - `test_non_member_gets_404_and_nothing_saved`: C(세 번째 사람)가 ME–W 방에 GET/POST → 404, 방 메시지 수 그대로
  - `test_send_rejects_empty_and_too_long`: `"   "` 400, `"가"*2001` 400
  - `test_other_member_message_lands_while_command_runs` (서비스 단위, `asyncio`): spy `climate`가 `asyncio.Event`를 기다리게 하고 ME의 `send("/온습도")`를 task로 띄운 뒤, W가 `send("잠깐")` → 그 시점 `messages(after=None)`에 `/온습도`와 `잠깐`이 이미 있다. Event를 풀면 결과가 마지막에 붙는다
- [ ] **Step 2: 실패 확인** — Run: `.venv/Scripts/python.exe -m pytest test/test_rooms_api.py -q` / Expected: FAIL
- [ ] **Step 3: 서비스, 라우터, deps, main 구현**
- [ ] **Step 4: 통과 확인** — Run: `.venv/Scripts/python.exe -m pytest test -q --ignore=test/test_open_search_repository.py --deselect test/test_json_chunk_repository.py` / Expected: 새 테스트 모두 PASS. 원래 있던 tmp 폴더 PermissionError(test_shares 1건)만 남는다
- [ ] **Step 5: Commit** — `git commit -m "feat(방): 사람끼리 대화 API — 목록, 방 열기, 보내기, 받아 오기"`

---

### Task 5: 화면 데이터 (api.js, rooms.js)

**Files:**
- Create: `web/src/rooms.js`, `web/src/rooms.test.js`
- Modify: `web/src/api.js`, `web/vite.config.js` (프록시에 `/people`, `/rooms`)

**Interfaces:**
- Produces (`api.js`): `listPeople()`, `openRoom(email) -> {id}`, `getRoomMessages(id, after = null) -> {id, members, messages}`, `sendRoomMessage(id, text) -> {messages}` (기존 `getJson`/`postJson` 사용)
- Produces (`rooms.js`, 순수 함수):
  - `mergeMessages(list, incoming)`: id로 중복 제거, id 오름차순
  - `lastId(list)`: 가장 큰 id, 없으면 `null`
  - `toScreen(m)`: `sender === null` → `{role:'agent', label:'하모하모', ranBy: m.ran_by_name, content, blocks, usedTools: m.used_tools, timestamp: m.created_at}`; `m.mine` → `{role:'user', content, timestamp}`; 그 외 → `{role:'other', senderName: m.sender_name, content, timestamp}`
  - `ROOM_POLL_MS = 3000`

- [ ] **Step 1: 테스트 쓰기** (`rooms.test.js`, 기존 `chats.test.js`처럼 `node:test` + `assert`)
  - `mergeMessages([{id:1},{id:3}], [{id:3},{id:2}])`의 id 목록 → `[1,2,3]`
  - `lastId([])` → `null`, `lastId([{id:4},{id:9}])` → `9`
  - `toScreen`: 하모하모/내 글/상대 글 세 경우의 `role`, `label`, `ranBy`, `senderName`
- [ ] **Step 2: 실패 확인** — Run: `cd web && npm test` / Expected: rooms.test.js FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Run: `cd web && npm test` / Expected: PASS (chats.test.js 포함)
- [ ] **Step 5: Commit** — `git commit -m "feat(방 화면): 방 API 호출과 메시지 합치기"`

---

### Task 6: 화면 (사이드바 탭, 방 화면)

**Files:**
- Create: `web/src/components/RoomView.jsx`
- Modify: `web/src/components/Sidebar.jsx` (+ `Sidebar.css`), `web/src/components/ChatMessage.jsx`, `web/src/components/ChatInput.jsx`, `web/src/App.jsx`

**Interfaces:**
- Consumes: Task 5 전부, `/commands`의 `room` 필드
- `Sidebar`에 props 추가: `tab: 'ai'|'people'`, `onTab(tab)`, `people`, `onOpenPerson(person)`, `activeRoomId`. 위에 `[하모하모] [사람]` 탭. 사람 탭: 이름, `last.content` 미리보기, 시각(`formatWhen`). 비었으면 `"아직 하모하모에 들어온 다른 사람이 없어요"`. 사람 탭에서는 "새 대화" 버튼과 공유 링크 목록을 숨긴다.
- `ChatMessage`: `role:'other'`(왼쪽, 아바타는 이름 첫 글자, 이름 표시). agent 역할에 `label`(기본 "에이전트"), `ranBy`가 있으면 이름 옆에 `"{ranBy}님이 실행"`. `onShare`가 없으면 공유 버튼 없음(지금 동작 그대로).
- `ChatInput`: prop `allowImages = true`. `false`면 사진 버튼과 붙여넣기/드롭 첨부를 끈다.
- `RoomView({ room: {id, name}, commands })`: 열 때 `getRoomMessages(id)`, `ROOM_POLL_MS`마다 `!document.hidden`이면 `getRoomMessages(id, lastId)` → `mergeMessages`. 보내는 동안(`sending`) 처리 중 표시. 보낸 응답의 messages도 `mergeMessages`. 방이 바뀌거나 닫히면 interval 정리. 에러는 `role:'error'` 메시지로 아래에 붙인다. 입력창은 `ChatInput`(`allowImages={false}`, `commands={commands.filter(c => c.room)}`, 빠른 버튼은 그대로).
- `App`: `tab`, `people`, `activeRoom` 상태. 앱이 뜰 때 `listPeople()`을 한 번 부른다(로그인한 사람이 목록에 기록되는 계기). 사람 탭을 열 때와 방에서 보낸 뒤 `listPeople()`. `activeRoom`이 있으면 메인 영역과 입력창 대신 `RoomView`. 새 대화(`handleClear`)나 AI 대화를 열면 `activeRoom = null`.

- [ ] **Step 1: 구현** (위 인터페이스대로)
- [ ] **Step 2: 빌드 확인** — Run: `cd web && npm run build && npm test` / Expected: 빌드 성공, 테스트 PASS
- [ ] **Step 3: 로컬에서 직접 확인** — 백엔드 `uvicorn app.main:app --port 8000`(CHAT_DB_DSN 없이 메모리), `npm run dev`. 로컬에는 oauth2-proxy가 없으니 브라우저 확장이나 vite 프록시 `headers`로 `X-Forwarded-Email`을 넣어 두 사람(`me@x`, `w@x`)을 번갈아 본다. 확인: 사람 탭에 상대가 뜬다 → 방 열기 → 글이 3초 안에 상대 화면에 뜬다 → `/도움말`이 방 명령어만 보여 준다 → `/모자이크`가 안내로 막힌다 → 사진 버튼이 없다 → AI 탭으로 돌아가면 기존 대화가 그대로다.
- [ ] **Step 4: Commit** — `git commit -m "feat(방 화면): 사이드바 사람 탭과 방 화면"`

---

### Task 7: 문서와 배포

**Files:**
- Modify: `docs/vision-agent-plan.md` (3.8단계 "사람끼리 대화" 절 추가, 81행의 옛 빠른 버튼 목록을 지금 것으로)

- [ ] **Step 1: 문서 고치기.** 테이블 네 개, API 네 개, 가족 관문(`app/family.py`), 방 명령어 규칙, 받아 오기 3초를 짧게 적는다.
- [ ] **Step 2: 전체 확인** — Run: `.venv/Scripts/python.exe -m pytest test -q --ignore=test/test_open_search_repository.py --deselect test/test_json_chunk_repository.py && cd web && npm test && npm run build` / Expected: 기존 환경 에러 1건 외 PASS, 빌드 성공
- [ ] **Step 3: Commit, push** — `git commit -m "docs: 사람끼리 대화 기록" && git push origin main`
- [ ] **Step 4: 이미지 CI 성공 확인 후 gitops 세션에 배포 요청** (`SendMessage`, 이름은 `ListAgents`로 다시 찾는다): dev-agent 이미지 `sha-<짧은 sha>`, 설정·Secret 변경 없음, 새 테이블은 앱이 시작할 때 `devagent` DB에 만든다(`devagent_app`에 CREATE 권한이 있는지 로그로 확인 부탁), 확인할 것은 Pod Running과 시작 로그에 에러가 없는지.
