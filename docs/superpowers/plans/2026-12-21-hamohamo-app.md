# 하모하모 앱과 알림 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** chat.hahamomo.com을 주소창 없이 여는 안드로이드 앱(TWA) "하모하모"를 만들고, 답 완료·가족 채팅·카드 결제 세 가지 Web Push 알림을 보낸다.

**Architecture:** 서버는 `app/push/` 패키지 하나(저장소, 보내기, 카드 감시)와 `app/api/push.py`를 더한다. 답 완료는 `AgentService`가, 가족 채팅은 `RoomService`가, 카드는 lifespan에서 띄운 백그라운드 감시 작업이 `PushSender`를 부른다. 보내기는 모두 백그라운드 작업이다. 화면은 12-12 PWA 작업(manifest, sw.js, 아이콘)을 가져와 서비스 워커가 "지금 보는 곳"을 창에 물어 띄울지 정하게 하고, 사이드바에 알림 설정을 둔다. 앱은 `android/`의 android-browser-helper `LauncherActivity` 하나다.

**Tech Stack:** Python 3.12, FastAPI, psycopg 3(async), `pywebpush` 2.x(`py_vapid`), pytest/pytest-asyncio, React 18, Vite, `node --test`, Kotlin + Gradle 8.11 + AGP 8.7, `com.google.androidbrowserhelper:androidbrowserhelper`

**Spec:** `docs/superpowers/specs/2026-12-20-hamohamo-app-design.md`

## Global Constraints

- 알림 종류 이름(코드, API, 설정 공통): `answer`(답 완료), `room`(가족 채팅), `card`(카드 결제).
- 설정 이름: `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_SUBJECT`, `CARD_OWNER_EMAIL`, `TWA_CERT_SHA256`(assetlinks에 넣을 서명 인증서 지문, 쉼표로 여러 개). `VAPID_SUBJECT`의 기대값은 정확히 `https://chat.hahamomo.com`.
- VAPID 키가 없거나 시작할 때 서명 시험이 실패하면 알림 기능 전체가 꺼진다: `GET /push/config`가 `{"enabled": false}`, 다른 `/push/*`는 404 `"알림을 쓸 수 없어요"`, 아무것도 보내지 않는다.
- 구독 endpoint 허용: `https`이고 호스트가 `fcm.googleapis.com`, `updates.push.services.mozilla.com`, `web.push.apple.com`, `*.notify.windows.com`. 아니면 400 `"알 수 없는 푸시 주소예요"`.
- 보낼 때 헤더: 세 종류 모두 `Urgency: high`. TTL은 `answer` 86400초, `room` 86400초, `card` 1800초. `Topic`은 `answer`에 대화 id, `room`에 방 id, `card`에는 없음. `vapid_claims`는 보낼 때마다 `{"sub": VAPID_SUBJECT}`를 새로 만든다.
- 페이로드 JSON: `{kind, title, body, url, tag}`. 본문 글은 80자 넘으면 79자 + `…`.
- 푸시 서비스 응답 404/410이면 그 구독을 지운다. 다른 실패는 로그만, 다시 보내지 않는다.
- `push_prefs`가 없는 종류는 켜짐. 설정은 사람(email) 단위.
- 가족 채팅: 받아 가기 쓰는 중 표시 `active=1`, 화면은 `document.hasFocus()` && 최근 60000ms 안의 입력일 때만 붙인다. 보내기 지연 5초.
- 카드: 10초마다, 재확인 창 5분, 오래된 행(`now - inserted_at > 30분`)과 늦은 행(`inserted_at - approved_at > 30분`)은 보내지 않는다. 마지막 id는 `push_state` 키 `card_last_id`.
- 앱: 패키지 `com.hahamomo.hamohamo`, 이름 하모하모, 시작 주소 `https://chat.hahamomo.com/`, Chrome(`com.android.chrome`) 고정, 알림 위임 켬. 아이콘은 `web/public/icons/`의 것을 쓴다(새로 그리지 않는다).
- 로그인 없이 열리는 새 경로는 `/.well-known/assetlinks.json` 하나뿐이다(gitops, 사용자 확인 뒤).
- LLM 호출을 늘리지 않는다.

## Review Focus

1. dev-agent가 카드 재확인 창(5분) 안에 재시작하면, 이미 보낸 결제를 다시 보내면 안 된다(이미 보낸 id 집합이 메모리라 비어 있다). 시작 후 첫 확인에서는 마지막 id 이하의 행을 보낸 것으로 친다. (Task 5 `test_restart_does_not_resend_window_rows`)
2. 남의 구독 endpoint를 `/agent`에 넣어도 그 기기로 내 답 알림이 가면 안 되고, 남의 endpoint를 `DELETE`로 지울 수 없다. (Task 3 `test_delete_only_own_subscription`, Task 4 `test_answer_push_skips_foreign_endpoint`)
3. 같은 endpoint로 다른 사람이 다시 등록하면(같은 휴대폰에서 다른 계정 로그인) 주인이 바뀌어야 한다. 예전 주인의 알림이 그 기기로 가지 않는다. (Task 1 `check_upsert_moves_owner`)
4. 명령어를 친 `send`는 메시지 2개를 저장하지만 알림은 하나, 기준 id는 마지막 메시지다. 보낸 글만 받아 가고 결과를 아직 못 받아 간 사람에게는 알림이 간다. (Task 4 `test_room_command_sends_one_push_judged_by_last_id`)
5. 푸시 하나가 예외로 끝나도(네트워크, 410) 답 응답과 방 응답은 성공해야 하고, 카드 감시 루프는 계속 돈다. (Task 2 `test_send_error_is_logged_not_raised`, Task 5 `test_run_survives_tick_error`)

---

### Task 1: 구독·설정·상태 저장소

**Files:**
- Create: `app/push/__init__.py`, `app/push/store.py`, `app/push/store_pg.py`
- Test: `test/test_push_store.py`, `test/test_push_store_pg.py`

**Interfaces:**
- Produces:
  - `KINDS: tuple[str, ...] = ("answer", "room", "card")`
  - `@dataclass Subscription(endpoint: str, email: str, p256dh: str, auth: str)`
  - `class PushStore(Protocol)`, 구현 `MemoryPushStore()`, `PostgresPushStore(dsn)` + `async migrate()`:
    - `async upsert(sub: Subscription) -> None` — 같은 endpoint면 email과 키를 바꾼다
    - `async get(endpoint: str) -> Subscription | None`
    - `async delete(endpoint: str, email: str | None = None) -> bool` — email이 있으면 그 사람 것일 때만
    - `async of(emails: Iterable[str]) -> list[Subscription]`
    - `async subscriber_emails() -> list[str]`
    - `async mark_success(endpoint: str) -> None`
    - `async prefs(email: str) -> dict[str, bool]` — 세 종류 모두, 행 없으면 True
    - `async set_prefs(email: str, prefs: dict[str, bool]) -> None` — KINDS 밖 키는 무시
    - `async get_state(key: str) -> str | None`, `async set_state(key: str, value: str) -> None`
- 테이블(Postgres): `push_subscriptions(endpoint text PK, email text NOT NULL, p256dh, auth, created_at, last_success_at)`, `push_prefs(email, kind, enabled, PK(email, kind))`, `push_state(key PK, value)`. `email` 인덱스.

- [ ] **Step 1: 공통 검사 함수와 메모리 테스트를 쓴다** (`test/test_room_store.py`의 `check_*` 방식): `check_upsert_moves_owner`(a가 등록한 endpoint를 b가 등록 → `get`의 email이 b, `of(["a"])`가 비어 있음), `check_delete_only_owner`(`delete(ep, "b")`는 a의 것이면 False이고 남아 있음, `delete(ep)`는 True), `check_prefs_default_on_and_ignore_unknown`(`prefs("a") == {"answer": True, "room": True, "card": True}`; `set_prefs("a", {"card": False, "x": False})` 뒤 card만 False), `check_state_roundtrip`, `check_subscriber_emails_distinct`.
- [ ] **Step 2: 실패 확인** — `pytest test/test_push_store.py -q` → ImportError
- [ ] **Step 3: `MemoryPushStore`, `PostgresPushStore` 구현.** Postgres는 `store_pg.py`(rooms)와 같은 요청마다 연결. upsert는 `ON CONFLICT (endpoint) DO UPDATE`.
- [ ] **Step 4: pg 테스트**(`TEST_PG_DSN` 없으면 skip, migrate 두 번, TRUNCATE) — 같은 `check_*`를 부른다. 로컬은 skip, CI에서 돈다.
- [ ] **Step 5: 통과 확인 후 커밋** `feat(알림): 구독·설정·상태 저장소`

### Task 2: 보내기(PushSender)와 VAPID 확인

**Files:**
- Create: `app/push/sender.py`
- Modify: `requirement.txt`(`pywebpush`), `app/config.py`(`vapid_private_key`, `vapid_public_key`, `vapid_subject: str = "https://chat.hahamomo.com"`, `card_owner_email`, `twa_cert_sha256`)
- Test: `test/test_push_sender.py`

**Interfaces:**
- Consumes: Task 1 `PushStore`, `Subscription`
- Produces:
  - `allowed_endpoint(url: str) -> bool`
  - `check_vapid(private_key: str, public_key: str, subject: str) -> str | None` — 문제 없으면 None, 있으면 이유. `Vapid.from_string(private_key)`로 `{"sub", "aud": "https://fcm.googleapis.com", "exp"}`에 서명해 보고, 개인 키에서 나온 공개 키(uncompressed point, base64url, `=` 없음)가 `public_key`와 같은지 본다.
  - `clip(text: str, limit: int = 80) -> str` — 첫 줄 기준이 아니라 공백 정리 후 자르기
  - `make_payload(kind, title, body, url, tag) -> dict`
  - `SendFn = Callable[[dict, str, dict, int, dict], int]` — `(subscription_info, data_json, vapid_claims, ttl, headers) -> HTTP status`. 기본 구현은 `pywebpush.webpush(...)`를 부르고 `WebPushException`의 `response.status_code`를 돌려준다.
  - `class PushSender(store: PushStore, private_key: str, subject: str, send: SendFn | None = None)`:
    - `async notify(emails: Iterable[str], kind: str, payload: dict, topic: str | None = None) -> int` — 그 종류를 끈 사람 빼고 모든 구독에 보낸다. 보낸 수.
    - `async notify_endpoint(email: str, endpoint: str, kind: str, payload: dict, topic: str | None = None) -> bool` — 구독이 그 email 것이고 그 사람이 kind를 켰을 때만.
    - `spawn(coro) -> None` — 작업 참조를 `set`에 잡아 두고, 끝나면 빼고, 예외는 `logger.exception`.
  - `TTL = {"answer": 86400, "room": 86400, "card": 1800}`

- [ ] **Step 1: 테스트 쓰기**: `test_allowed_endpoint`(fcm https 허용, `http://fcm.googleapis.com/...`, `https://10.0.0.1/`, `https://evil.com/fcm.googleapis.com` 거절, `https://db5p.notify.windows.com/w/..` 허용), `test_check_vapid_ok_and_mismatch`(`Vapid().generate_keys()`로 만든 쌍은 None; 다른 공개 키·subject `https://chat.hahamomo.com/`는 이유 문자열), `test_notify_headers_ttl_topic_and_fresh_claims`(가짜 send가 받은 것: answer ttl 86400, headers `{"Urgency": "high", "Topic": "<id>"}`, card는 Topic 없음, ttl 1800; 두 번 보낸 claims 객체가 서로 다른 dict이고 `{"sub": subject}`), `test_notify_skips_disabled_kind`, `test_gone_subscription_is_deleted`(410, 404 → store에서 사라짐; 500 → 남음), `test_notify_endpoint_requires_owner_and_pref`, `test_send_error_is_logged_not_raised`(send가 예외 → notify가 0을 돌려주고 예외 없음), `test_clip`.
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현.** send는 동기라 `asyncio.to_thread`로 부른다. 성공(2xx)이면 `mark_success`.
- [ ] **Step 4: 통과 확인**, 전체 `pytest -q` 회귀 없음
- [ ] **Step 5: 커밋** `feat(알림): Web Push 보내기와 VAPID 확인`

### Task 3: 알림 API와 앱 연결

**Files:**
- Create: `app/api/push.py`
- Modify: `app/deps.py`(`get_push(request) -> PushSender | None`, `get_push_store`), `app/main.py`(lifespan에서 `build_push(cfg)`: 저장소 만들고 `check_vapid`, 실패면 `logger.error` 후 None; `app.state.push`, `app.state.push_public_key`; 라우터 등록), `web/vite.config.js`(`/push` 프록시)
- Test: `test/test_push_api.py`

**Interfaces:**
- Consumes: Task 1, 2
- Produces (모두 `X-Forwarded-Email` 없으면 401 `"로그인이 필요해요"`; 알림이 꺼져 있으면 config 빼고 404 `"알림을 쓸 수 없어요"`):
  - `GET /push/config` → `{"enabled": bool, "public_key": str | null}`
  - `POST /push/subscriptions` `{"endpoint": str, "keys": {"p256dh": str, "auth": str}}` → 204. endpoint 2048자 넘거나 허용 밖이면 400.
  - `DELETE /push/subscriptions` `{"endpoint": str}` → 204(내 것이 아니면 아무 일 없이 204)
  - `GET /push/prefs` → `{"answer": bool, "room": bool, "card": bool}`, `PUT /push/prefs` 같은 모양(일부만 와도 됨) → 바뀐 전체
  - `build_push(cfg: Settings) -> tuple[PushSender | None, PushStore | None]`

- [ ] **Step 1: 테스트 쓰기**(`dependency_overrides`로 `MemoryPushStore` + 가짜 send의 `PushSender`): `test_config_disabled_when_no_push`, `test_requires_login`, `test_register_and_reregister_changes_owner`, `test_rejects_unknown_endpoint_host`, `test_delete_only_own_subscription`, `test_prefs_roundtrip_partial_put`, `test_build_push_off_without_keys_or_bad_subject`(subject `https://chat.hahamomo.com/` → None)
- [ ] **Step 2: 실패 확인** → **Step 3: 구현** → **Step 4: 통과, 전체 회귀 없음**
- [ ] **Step 5: 커밋** `feat(알림): 구독과 설정 API`

### Task 4: 답 완료와 가족 채팅 알림

**Files:**
- Modify: `app/agent/service.py`(`AgentService.__init__(..., push: PushSender | None = None)`, `answer(..., push_endpoint: str | None = None)`), `app/api/agent.py`(Form `push_endpoint: str | None`, 2048자), `app/rooms/service.py`, `app/api/rooms.py`(`active: int = 0` 쿼리), `app/main.py`(두 서비스에 `app.state.push` 넘기기)
- Test: `test/test_push_notifications.py`

**Interfaces:**
- Consumes: Task 2 `PushSender.notify`, `notify_endpoint`, `spawn`, `make_payload`, `clip`
- Produces:
  - 답 완료: `save_turn` 다음에 `push.spawn(push.notify_endpoint(owner, push_endpoint, "answer", payload, topic=conv_id))`. payload: title `"하모하모 답이 왔어요"`, body `f"{대화 제목}\n{clip(답 첫 줄)}"`, url `f"/?c={id}"`, tag `id`. owner가 비면 보내지 않는다.
  - `RoomService(store, registry, push: PushSender | None = None, notify_delay: float = 5.0)`
  - `RoomService.messages(room_id, me, after, active: bool = False)` — active이고 받은 글이 있으면 `self._seen[(room_id, me)] = max(기존, 받은 마지막 id)`
  - `RoomService.send`: 저장 끝난 뒤 `push.spawn(self._notify_room(room_id, me, members, last_id, text))`. `_notify_room`은 `notify_delay` 뒤 `seen < last_id`인 참여자(보낸 사람 제외)에게 `notify(..., "room", payload, topic=room_id)`. payload: title 보낸 사람 이름(`@` 앞), body `clip(text)`, url `f"/?room={room_id}"`, tag room_id.

- [ ] **Step 1: 테스트 쓰기**(가짜 send가 받은 (endpoint, payload, headers) 기록, `notify_delay=0`, 백그라운드 작업은 `await asyncio.sleep(0)` 몇 번 또는 `PushSender`의 작업 집합을 `gather`): `test_answer_push_to_question_device_only`(내 구독 둘 중 넘긴 endpoint 하나에만), `test_answer_push_skips_foreign_endpoint`, `test_answer_push_respects_pref_and_missing_field`, `test_command_answer_also_pushes`, `test_room_push_to_other_member_not_sender`, `test_room_push_skipped_for_active_reader`(상대가 `active=True`로 그 글까지 받아 감 → 안 감; `active=False`로 받아 감 → 감), `test_room_command_sends_one_push_judged_by_last_id`, `test_rooms_api_passes_active_flag`(`GET ...?after=0&active=1`)
- [ ] **Step 2: 실패 확인** → **Step 3: 구현** → **Step 4: 통과**(`test_rooms_api.py`, `test_service.py` 회귀 없음)
- [ ] **Step 5: 커밋** `feat(알림): 답 완료와 가족 채팅 알림`

### Task 5: 카드 결제 감시

**Files:**
- Create: `app/push/card_watch.py`
- Modify: `app/main.py`(lifespan: push, `ledger_dsn`, `card_owner_email`이 모두 있을 때만 `asyncio.create_task(watcher.run())`, 끝날 때 cancel)
- Test: `test/test_card_watch.py`

**Interfaces:**
- Consumes: Task 1 `PushStore.get_state/set_state/subscriber_emails`, Task 2 `PushSender.notify`, `app.family.is_family`
- Produces:
  - `@dataclass CardRow(id: int, inserted_at: datetime, approved_at: datetime, card: str, kind: str, merchant: str, amount_krw: int | None, currency: str | None, amount_foreign: Decimal | None)`
  - `class CardSource(Protocol)`: `async max_id() -> int | None`, `async rows_since(after_id: int) -> list[CardRow]`(id > after_id 또는 최근 5분, id 순). 구현 `PostgresCardSource(dsn)`(statement_timeout 5000ms, autocommit, `card_payments.py`와 같은 연결 방식)
  - `card_body(row: CardRow) -> str` — `"스타벅스 4,500원 · 신한"`, 원화+외화 `"AMAZON 18,000원(12.50 USD) · 신한"`, 외화만 `"AMAZON 12.50 USD · 신한"`, kind `cancel`이면 금액 뒤에 `" 취소"`
  - `card_owner(row: CardRow, owner_email: str) -> str` — 지금은 늘 owner_email(결제 주인 찾기 한 곳)
  - `class CardWatcher(source, store, push, owner_email, now=lambda: datetime.now(UTC), interval=10.0)`: `async tick() -> int`, `async run() -> None`
  - payload: title `"카드 결제"`, body `card_body`, url `"/"`, tag `f"card-{id}"`, Topic 없음

tick 순서(이 순서가 결정이다):
1. `card_last_id`가 없으면 `max_id() or 0`을 저장하고 0을 돌려준다.
2. `rows_since(last)`. 시작 후 첫 tick이면 `id <= last`인 행을 보낸 것으로 기록만 한다(Review Focus 1).
3. 이미 보낸 id면 건너뛴다. 오래된 행·늦은 행은 보내지 않고 보낸 것으로 기록한다.
4. 받을 사람 = `subscriber_emails()` 중 `is_family`이고 `card_owner(row)`가 아닌 사람. 있으면 `notify(..., "card", ...)`.
5. 마지막 id를 본 행의 최대 id로 올린다. 보낸 id 기록은 5분 넘은 것을 지운다.

- [ ] **Step 1: 테스트 쓰기**(가짜 source, 고정 now): `test_first_tick_starts_at_max_id`, `test_sends_new_row_to_family_not_owner`, `test_late_commit_lower_id_in_window_is_sent_once`, `test_restart_does_not_resend_window_rows`, `test_skips_stale_and_late_rows_but_advances`, `test_card_body_formats`(국내, 해외 둘, 취소), `test_run_survives_tick_error`(source가 한 번 예외 → 다음 tick 진행)
- [ ] **Step 2: 실패 확인** → **Step 3: 구현** → **Step 4: 통과**
- [ ] **Step 5: 커밋** `feat(알림): 카드 결제 감시`

### Task 6: assetlinks와 PWA 파일

**Files:**
- Create: `app/api/well_known.py`; `web/public/manifest.webmanifest`, `web/public/icons/*.png`(3개, `pwa-install` 워크트리에서 복사)
- Modify: `app/main.py`(`mimetypes.add_type("application/manifest+json", ".webmanifest")`, 라우터를 정적 마운트보다 앞에), `web/index.html`(manifest `crossorigin="use-credentials"`, theme-color), `web/src/main.jsx`(SW 등록, 공유 화면 제외)
- Test: `test/test_well_known.py`

**Interfaces:**
- Produces: `GET /.well-known/assetlinks.json` → `[{"relation": ["delegate_permission/common.handle_all_urls"], "target": {"namespace": "android_app", "package_name": "com.hahamomo.hamohamo", "sha256_cert_fingerprints": [...]}}]`, `TWA_CERT_SHA256`이 비면 404. 로그인 헤더를 보지 않는다.

- [ ] **Step 1: 테스트**: `test_assetlinks_lists_fingerprints`(쉼표 두 개 → 리스트 둘, 공백 제거, 대문자), `test_assetlinks_404_when_unset`, `test_manifest_mime`(TestClient로 `web_dist` 임시 폴더에 manifest 두고 content-type 확인은 어려우면 `mimetypes.guess_type` 확인으로 대신)
- [ ] **Step 2~4: 실패 → 구현 → 통과**. manifest 내용은 워크트리 것 그대로(이름 하모하모, `#0d1117`).
- [ ] **Step 5: 커밋** `feat(앱): assetlinks와 PWA manifest·아이콘`

### Task 7: 서비스 워커 — 띄울지 정하기와 알림 누르기

**Files:**
- Create: `web/public/push-filter.js`(서비스 워커와 테스트가 같이 쓰는 순수 함수. `globalThis.hamoPush = {...}`로 내보낸다), `web/src/push-filter.test.js`
- Create/Modify: `web/public/sw.js`(워크트리 것에서: `importScripts('/push-filter.js')`, push에서 보이는 창에 묻기, `openFromNotification` 채우기)

**Interfaces:**
- Produces:
  - `hamoPush.shouldShow(payload, replies) -> boolean` — replies는 보이는 창들의 답(`{type, id}` 또는 `null`=1초 안에 답 없음). 하나라도 막으면 false: `answer`는 `{type:'conversation', id:<tag>}` 또는 `{type:'new'}`, `room`은 `{type:'room', id:<tag>}`. `card`는 늘 true.
  - `hamoPush.ASK_TIMEOUT_MS = 1000`
  - 창에 묻는 메시지: `postMessage({type: 'hamo-viewing?'}, [port])`, 답은 `MessageChannel` 포트로 `{type, id}`.
  - 누르기: `visibilityState`와 상관없이 열린 창이 있으면 첫 창 `focus()` 후 `navigate(url)`, 없으면 `openWindow(url)`.

- [ ] **Step 1: 테스트**: `shouldShow`의 표 — answer/같은 대화 → false, answer/다른 대화 → true, answer/new → false, answer/none → true, answer/null(시간 초과) → true, room/같은 방 → false, room/다른 방 → true, card/어떤 답이든 → true, 창 없음 → true
- [ ] **Step 2~4: 실패 → 구현 → `npm test` 통과**
- [ ] **Step 5: 커밋** `feat(앱): 서비스 워커가 보는 화면을 물어 알림을 거른다`

### Task 8: 화면 — 주소로 열기, 보는 곳 답하기, 알림 설정, 쓰는 중 표시

**Files:**
- Create: `web/src/push.js`(순수 함수 + 구독 흐름), `web/src/push.test.js`, `web/src/components/NotifySettings.jsx`(+ css는 `Sidebar.css`에)
- Modify: `web/src/api.js`(`getPushConfig`, `savePushSubscription`, `deletePushSubscription`, `getPushPrefs`, `putPushPrefs`, `sendMessage(..., pushEndpoint)`, `getRoomMessages(id, after, active)`), `web/src/App.jsx`, `web/src/components/RoomView.jsx`, `web/src/components/Sidebar.jsx`

**Interfaces:**
- Produces (`push.js`):
  - `openTarget(search: string) -> {type:'conversation', id} | {type:'room', id} | null` — `?c=`, `?room=`
  - `viewing({ chatId, pending, roomId }) -> {type, id?}` — 방이 열려 있으면 room, id 있는 대화면 conversation, id 없고 pending이면 new, 아니면 none
  - `isActive({ hasFocus, lastInputAt, now }) -> boolean`, `ACTIVE_MS = 60000`
  - `urlFor(view) -> string` — `replaceState`용(`/?c=`, `/?room=`, `/`)
  - `currentEndpoint() -> Promise<string|null>`, `enablePush(publicKey) -> Promise<string>`(권한 요청 → `pushManager.subscribe({userVisibleOnly: true, applicationServerKey})` → 서버 등록)
- App: 시작 때 `openTarget(location.search)`로 대화(`getConversation` → `loaded`)나 방(사람 목록에서 room_id로 찾아 열기)을 연다. 보는 곳이 바뀌면 `history.replaceState(null, '', urlFor(view))`. `navigator.serviceWorker`의 `message`에서 `hamo-viewing?`이면 `viewing(...)`을 포트로 답한다(최신 상태는 ref로). `handleSend`에서 `currentEndpoint()`를 `sendMessage`에 넘긴다.
- RoomView: 키보드·마우스·터치 입력 시각을 ref에 두고, 받아 오기마다 `isActive(...)`면 `active=1`.
- NotifySettings: 사이드바 탭 아래 공통 영역 맨 아래 "🔔 알림" 펼침. config가 꺼져 있으면 "지금은 알림을 쓸 수 없어요". [이 기기에서 알림 켜기](이미 구독이면 "이 기기 알림 켜짐"), 종류별 체크 세 개(답 완료, 가족 채팅, 카드 결제) — 바꾸면 바로 `PUT`. 권한 거부면 "브라우저 설정에서 알림을 허용해 주세요".

- [ ] **Step 1: 테스트**(`push.test.js`): `openTarget` 셋, `viewing` 넷(room 우선, conversation, new, none), `isActive`(포커스 없음 → false, 59초 → true, 61초 → false), `urlFor`
- [ ] **Step 2~4: 실패 → 구현 → `npm test`, `npm run build` 통과**
- [ ] **Step 5: 브라우저 확인**(로컬 `uvicorn` + 빌드 화면, Playwright): `/?c=<id>`로 그 대화가 열림, 대화를 바꾸면 주소가 바뀜, 알림 설정이 보이고 꺼짐 안내가 나옴(키 없는 로컬)
- [ ] **Step 6: 커밋** `feat(앱): 주소로 열기, 알림 설정, 쓰는 중 표시`

### Task 9: 안드로이드 앱(TWA)과 배포 이미지

**Files:**
- Create: `android/settings.gradle.kts`, `android/build.gradle.kts`, `android/gradle.properties`(ledger와 같은 버전: AGP 8.7.3, Kotlin 2.1.0, Gradle 8.11.1, compileSdk/targetSdk 35, minSdk 26), `android/app/build.gradle.kts`(서명은 ledger와 같은 환경변수 방식, `KEY_ALIAS`는 ledger 답대로), `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/res/values/strings.xml`(`asset_statements`), `android/app/src/main/res/mipmap-*`(웹 아이콘에서 만든 런처 아이콘), `android/app/src/main/java/com/hahamomo/hamohamo/LauncherActivity.kt`, `android/dist/Dockerfile`, `android/dist/nginx.conf`, `android/README.md`, `.github/workflows/android.yml`

**결정(ledger 세션 답을 받은 뒤 확정):** 서명 키를 하모수집과 같이 쓸지, 배포 이미지 이름과 경로(`hamohamo-dist`, `/hamohamo/hamohamo.apk`).

- 매니페스트는 android-browser-helper의 `demos/twa-basic`을 따른다: `LauncherActivity`(DEFAULT_URL `https://chat.hahamomo.com/`, 상태 바·스플래시 색 `#0d1117`), `DelegationService`(알림 위임, `android.support.customtabs.trusted.TRUSTED_WEB_ACTIVITY_SERVICE`), `POST_NOTIFICATIONS` 권한과 라이브러리의 권한 요청 처리, `asset_statements` meta-data, `https://chat.hahamomo.com` 인텐트 필터(autoVerify).
- Chrome 고정: `LAUNCHING_BROWSER` 메타데이터가 쓰는 버전에 있으면 그것, 없으면 `LauncherActivity`를 상속해 `com.android.chrome`만 쓰게 재정의. Chrome이 없으면 안내 토스트 후 종료.
- CI: ledger `android.yml`과 같은 모양(paths `android/**`). 단위 테스트는 없으니 `assembleRelease`만. 배포 이미지를 띄워 `.apk` content-type과 디렉터리 목록 막힘을 확인한 뒤 푸시.
- PC에 SDK가 없으므로 확인은 CI 실행(`gh workflow run android.yml --ref feat/hamohamo-app`)으로 한다.

- [ ] **Step 1: 파일 작성** → **Step 2: CI 실행 통과, APK 아티팩트 생김** → **Step 3: `keytool -printcert -jarfile`로 지문 확인, `TWA_CERT_SHA256` 값으로 기록** → **Step 4: 커밋** `feat(앱): 하모하모 안드로이드 앱(TWA)`

### Task 10: 문서, PR, 다른 세션 요청, 확인 단계

- [ ] **Step 1:** `README.md`에 알림 설정 이름과 꺼짐 조건, `android/README.md`에 설치 방법(하모수집 README의 설치 절 방식)
- [ ] **Step 2:** 전체 `pytest -q`, `npm test`, `npm run build` 통과 후 푸시, PR 생성
- [ ] **Step 3: gitops 세션 요청**(파일과 위치를 적어서): Secret `dev-agent-push`(키 `vapid-private-key`, `vapid-public-key`를 gitops가 만들어 봉인), deployment 환경변수 `VAPID_PRIVATE_KEY`/`VAPID_PUBLIC_KEY`(Secret에서), `VAPID_SUBJECT=https://chat.hahamomo.com`, `CARD_OWNER_EMAIL`(사용자 email), `TWA_CERT_SHA256`, apps-web에 `/hamohamo/`, 병합 뒤 이미지 태그. **assetlinks 로그인 건너뛰기는 별도 요청으로 나누고, 사용자 확인 뒤에 보낸다.**
- [ ] **Step 4:** 배포 뒤 확인(gitops 세션 결과로): `/push/config`가 enabled, 로그에 VAPID 오류 없음, 카드 감시 시작 로그
- [ ] **Step 5: 사용자가 할 일(실제 휴대폰에서만 확인되는 것)**
  1. apps.hahamomo.com/hamohamo/에서 APK를 받아 설치하고 아이콘을 누르면 **주소창 없이** 열리는지(assetlinks 검증). 주소창이 보이면 알려 주기.
  2. 앱의 사이드바 "🔔 알림"에서 이 기기 알림 켜기 → Android 알림 권한 허용.
  3. **화면을 끈 채 주머니에 둔 휴대폰**에 알림이 오는지: PC에서 가족 채팅 글 보내기(휴대폰 쪽 사람에게), 카드 결제 하나.
  4. 휴대폰에서 질문하고 바로 홈으로 나가 답 완료 알림이 오는지, PC로 질문했을 때 휴대폰이 울리지 않는지.
  5. 알림을 누르면 맞는 화면(그 대화, 그 방, 첫 화면)이 열리는지.
- [ ] **Step 6: 사용자가 돌아오면 한 번 보여 줄 값:** TTL 24시간/30분, Chrome 고정, 쓰는 중 60초, 대기 5초.
