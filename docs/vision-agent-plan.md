# dev-agent: 홈랩 비전 에이전트 확장 계획 (2026-12-10)

receipt-ocr 세션, blur-util 세션, gitops 세션이 상의하고 사용자가 확정한 내용이다.
이 문서를 읽은 dev-agent 세션이 구현을 맡는다.

## 목표

앱마다 따로 들어가지 않고 채팅 한 곳에서 비전 앱을 쓴다.
- "이 사진 얼굴 가려줘" → blur-util
- "이 영수증 정리해줘" → receipt-ocr
- "이번 달 영수증 합계 얼마야?" → 영수증 DB 조회
- "어제 거실 습도 어땠어?" → room-climate 온습도(차트)

입구는 웹 채팅 화면이다. 텔레그램 봇은 나중에 같은 API를 부르는 어댑터로 붙인다.

## 확정된 결정

| 항목 | 결정 | 이유 |
|---|---|---|
| 레포 | dev-agent 확장 | FastAPI async 구조, LLM 팩토리가 이미 있다 |
| LLM | Gemini, function calling | 도구 목록이 프롬프트 문자열에 하드코딩된 지금 방식은 도구가 늘면 유지가 어렵다 |
| Gemini 키 (2026-12-11 사용자 결정) | AI Studio **무료 등급** API 키(결제 연결 없음). Flash 계열 모델 | 비용을 내지 않는다. 구독 OAuth를 서버에서 쓰는 것은 Antigravity 약관 위반이라 쓰지 않는다. 무료 등급 입력은 Google 제품 개선에 쓰일 수 있지만, 원칙 1·3 덕분에 나가는 것은 질문 텍스트와 도구 정의뿐이다. 나중에 로컬 LLM으로 바꿀 수 있게 `LLM_BACKEND`로 고른다 |
| 코드 검색 도구(search_repo, retrieve_docs) | 1단계에서는 끈다 | Bedrock 임베딩과 OpenSearch에 묶여 있고 클러스터에 OpenSearch가 없다. 코드는 지우지 말고 등록만 뺀다 |
| 기존 blur 도구(MinIO → vision-server) | 제거 | vision-server는 배포된 적 없는 프로토타입이고 blur-util과 기능이 겹친다. MinIO도 배포돼 있지 않다 |
| 이미지 전달 | 각 앱에 multipart로 직접 보낸다 | 앱마다 자기 PVC에 저장하는 구조를 그대로 둔다 |
| 서버 간 인증 | JWT (Keycloak client_credentials) | 메시와 내부 CA가 없다. 각 앱의 oauth2-proxy를 그대로 입구로 쓴다 |
| 영수증 질의 | Gemini가 SQL을 만들고 에이전트가 실행한다 | 결과는 Gemini에 다시 넘기지 않고 표로 보여 준다 |
| 온습도 차트 (2026-12-11 추가) | room-climate가 시계열 JSON을 주고 채팅 화면이 브라우저에서 그린다 | 원칙 3처럼 데이터를 Gemini를 거치지 않고 화면에 바로 보여 줄 수 있고, 같은 차트 블록을 다른 앱 데이터에도 쓸 수 있다. 서버가 그린 이미지는 인증과 재사용이 어렵다 |

## 지켜야 할 원칙

1. **원본 사진은 Gemini에 보내지 않는다.** 도구 선택에는 사용자 텍스트와 "첨부 이미지 n장" 같은 메타데이터만 넘긴다. 이미지 바이트는 에이전트가 도구로만 넘긴다.
2. **자동 결과를 확정하지 않는다.** blur와 receipt 모두 사람이 확인하는 화면이 있다. 에이전트는 작업을 만들고 그 화면 링크(review_url)를 돌려준다. 채팅에 자동 결과를 붙일 때는 "확인 전 자동 결과"라고 표시한다.
3. **OCR 결과와 DB 조회 결과는 Gemini에 넘기지 않는다.** 화면에 그대로 보여 준다.
4. **사용자를 대신해 부른다.** 에이전트는 로그인한 사용자의 **Keycloak email**을 `X-Agent-User` 헤더로 넘긴다. 웹 채팅 앞의 oauth2-proxy가 주는 `X-Forwarded-Email`을 쓴다. preferred_username은 쓰지 않는다. 앱들이 소유자를 email로 식별하기 때문에, 이름을 넘기면 확인 화면이 404가 된다. 각 앱은 호출자가 dev-agent 서비스 계정(email `dev-agent@agents.hahamomo.com`)일 때만 이 헤더를 믿는다. 영수증 DB의 사용자 범위도 같은 email로 건다.
   - 예외: room-climate는 집 공용 데이터라 `X-Agent-User`를 쓰지 않는다(보내도 무시한다).

## 구조

```
브라우저 ── oauth2-proxy(사람 로그인) ── dev-agent
                                          │
                                          ├─ Gemini: 질문 텍스트 + 도구 정의 → 도구 호출 결정
                                          │
                                          ├─ blur 도구 ───── Bearer JWT ──→ blur.blur.svc (oauth2-proxy → blur-util)
                                          ├─ receipt 도구 ── Bearer JWT ──→ receipt-ocr (oauth2-proxy → app)
                                          ├─ receipt_query 도구 ─ receipts_ro ─→ pg-rw.postgres.svc/receipts
                                          └─ climate 도구 ── Bearer JWT ──→ room-climate (oauth2-proxy → app)
```

서비스 계정 토큰은 `client_credentials`로 받아 만료 전까지 캐시한다.

## 단계

### 1단계: 뼈대 바꾸기
- `app/llm`에 Gemini 클라이언트를 추가하고 `factory.py`에서 고를 수 있게 한다(`LLM_BACKEND=gemini|bedrock`).
- 도구 레지스트리를 만든다. 도구 하나는 이름, 설명, 인자 JSON 스키마, async 실행 함수로 이루어진다. Gemini function declaration은 레지스트리에서 자동으로 만든다.
- `AgentService` 루프를 function calling 방식으로 바꾼다. 최대 반복 10회는 유지한다.
- 기존 blur 도구와 `app/vision/client.py`를 제거하고, 코드 검색 도구는 레지스트리에서 뺀다.
- `POST /agent`는 multipart(질문 텍스트 + 이미지 0장 이상)를 받는다.

### 2단계: 도구
- **blur**: 아래 "blur-util 에이전트 API" 스펙대로 부른다.
- **receipt**: 아래 "receipt-ocr 에이전트 API" 스펙대로 부른다.
- **receipt_query**: 아래 "SQL 안전장치"를 모두 지킨다.
- **climate**: 아래 "room-climate 에이전트 API" 스펙대로 부른다.

### 3단계: 웹 채팅 화면
- dev-agent가 서빙하는 정적 페이지 하나. 메시지 입력, 이미지 첨부, 응답 렌더링(텍스트, 링크 카드, 표, 차트).
- **차트 블록 (2026-12-11 사용자 결정)**: 응답에 `{"type":"chart","kind":"line","title","unit","series":[{"name","points":[{"t","v"}]}],"link"}` 같은 블록을 넣고 브라우저에서 그린다.
  - 도구 결과를 그대로 블록으로 바꾼다. 시계열 값은 Gemini에 넘기지 않는다(원칙 3). Gemini에는 "차트 1개, 거실·침실, 24시간" 같은 요약만 준다.
  - 온도와 습도는 단위가 달라 차트 두 개로 나눈다. 바깥 날씨는 점선 시리즈로 함께 그린다.
  - 점이 없는 구간도 선을 그냥 잇는다(2026-12-11 사용자 결정).
  - 차트 라이브러리는 정적 파일로 함께 서빙한다(CDN에 기대지 않는다).
  - 나중에 영수증 월별 합계 같은 다른 데이터도 같은 블록(kind `bar` 등)으로 그린다.
- 대화 기록은 처음에는 서버 메모리에 둔다. 배포 후 필요하면 Valkey로 옮긴다.

### 3.5단계: 버튼과 채팅 명령어 (2026-12-11 사용자 결정)
- 정해진 작업은 LLM 없이 명령어로 바로 실행한다. 무료 등급 하루 호출 수를 쓰지 않고, 영수증 조회는 우리가 쓴 SQL만 실행한다.
- 명령어(`app/agent/commands.py`): `/모자이크`(별칭 `/가리기`), `/영수증`, `/온습도 [지금|하루|일주일|한달] [방…]`, `/조회 [이번달|가게별|월별|품목]`, `/가계부 [이번달|일주일|2주|한달|N일]`(기본 최근 1주, 별칭 `/카드`), `/도움말`. 영어 별칭도 받는다.
- 자주 쓰는 것만 입력창 위 버튼으로 둔다: 온습도, 가계부, 이번 달 합계. 사진 명령어(모자이크, 영수증)는 버튼 없이 명령어로만 쓴다. 버튼은 명령어를 대신 보낼 뿐이다.
- 명령어 결과도 대화 기록에 남겨서, 이어지는 자유 질문이 흐름을 안다. 자유 질문만 Gemini가 처리한다.
- 화면은 `GET /commands`로 목록을 받아 `/` 자동완성에 쓴다.

### 3.6단계: 대화 기록 저장 (2026-12-11 사용자 결정: 기한 없이 보관)
- 저장소: pg-rw.postgres.svc/devagent, role devagent_app, Secret `dev-agent-chat-db`(url) → `CHAT_DB_DSN`. 비우면 메모리.
- 테이블(앱이 시작할 때 생성): `conversations`(id, owner, title, llm_state, pending_calls), `messages`(role, content, blocks, used_tools, image_count).
- 사진은 저장하지 않고 장수만 남긴다. 영수증 조회 표 같은 블록은 그대로 저장된다.
- 요청마다 저장소에서 LLM 상태를 되살리고 성공하면 저장한다. 되살릴 때 최근 60개 내용만 모델에 보낸다(사용자 글 경계에서 자름).
- API: `GET /conversations`, `GET /conversations/{id}`, `DELETE /conversations/{id}`. 주인은 X-Forwarded-Email이고 남의 대화는 404.
- 주의: 공유 pg 클러스터에 아직 백업이 없다(gitops 확인, 2026-12-11). 워커 한 대의 로컬 디스크가 죽으면 대화 기록도 사라진다.

### 3.7단계: 공유 링크 (HMO-9, 2026-12-11)
에이전트 답 하나를 `chat.hahamomo.com/s/<토큰>`으로 바깥 사람에게 보낸다. 받는 사람은 로그인 없이 읽기 전용으로 본다.
- 링크를 만들 때 그 답을 복사해 `shares` 테이블에 둔다(스냅숏). 대화가 이어져도 링크 내용은 바뀌지 않는다.
- 스냅숏에 넣는 것: 바로 앞 사용자 질문, 답 글, chart(홈랩 화면 link는 지움), table(sql은 지움), image(미리보기 경로와 caption만). **link 블록과 모르는 블록은 넣지 않는다**(`snapshot_blocks`). link는 바깥 사람이 열 수 없는 홈랩 화면 주소라서다.
- 사진(2026-12-11 사용자 결정): 사진 자체는 저장하지 않는다. 공개 화면이 `/api/s/{token}/images/{순번}`을 열면 그때 링크 만든 사람 자격(X-Agent-User)으로 blur에서 받아 그대로 내보낸다. blur가 24시간 뒤 지우면 링크에서도 사진만 빠지고("만료됐어요. 24시간이…") 글·차트·표는 남는다. 확인 전 자동 모자이크도 공유할 수 있고, 화면이 "자동 모자이크(확인 전)"를 표시하며 공유 창이 경고한다. 공개 JSON에는 blur 경로와 주인 email을 내보내지 않는다.
- 토큰은 `secrets.token_urlsafe(32)`(43자). 유효기간은 1, 7(기본), 30일. 대화를 지우면 그 대화의 링크도 지운다(FK cascade).
- 메시지 id: `messages.id`를 `GET /conversations/{id}`의 각 메시지 `id`와 `/agent` 응답의 `message_id`로 내보낸다. 공유는 이 id로 서버가 저장된 답을 찾아 만든다(화면이 내용을 보내지 않는다).
- 로그인 API(주인은 X-Forwarded-Email, 없으면 401): `POST /shares/preview`(보일 내용, 저장 안 함), `POST /shares`, `GET /shares`(살아 있는 것만), `DELETE /shares/{token}`.
- 공개 API: `GET /s/{token}`(index.html), `GET /api/s/{token}`(스냅숏 JSON). email 헤더를 읽지 않는다. 끊김·만료·없음은 모두 404 "만료됐어요". `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow`, `Referrer-Policy: no-referrer`.
- 화면: 답마다 "링크 공유" 버튼 → 경고 한 줄과 미리보기를 보고 유효기간을 골라 만든다 → 복사 또는 휴대폰 공유 창. 사이드바 아래 "공유한 링크"에서 끊는다. `main.jsx`가 `/s/...` 주소면 채팅 앱 대신 공유 화면만 그린다(로그인 API를 부르지 않는다).
- 인프라(gitops): oauth2-proxy `--skip-auth-route=GET=`로 `^/s/`, `^/api/s/`, `^/assets/`(공유 화면의 JS·CSS 번들). 예외 경로에서는 oauth2-proxy가 클라이언트가 보낸 X-Forwarded-Email을 지운다. 요청 수 제한은 걸지 않는다(Traefik이 출발지 IP를 노드 IP로 보므로 IP당 제한이 전체 제한이 된다. 토큰이 256비트라 추측은 불가능).
- 캡처 공유(2026-12-11 사용자 요청): 공유 창의 "캡처로 보내기"가 미리보기 카드(질문과 답 한 세트)를 PNG로 만든다(`web/src/capture.js`, html-to-image). 휴대폰은 공유 창(Web Share API, 파일)으로, 파일 공유가 안 되는 브라우저는 내려받기. 서버를 거치지 않고 만료·회수가 없다.
- 외부 접속(2026-12-11 사용자 결정): chat.hahamomo.com은 원래 집 LAN·Tailscale 전용이었다. 밖에서 휴대폰으로 쓰고 링크를 바깥 사람에게 보내려고 chat 서비스만 인터넷에 연다(로그인은 그대로). 다른 서비스는 닫아 둔다. gitops 작업.

### 3.8단계: 사람끼리 대화 (2026-12-16)
하모하모 안에서 가족끼리 1:1로 이야기한다. AI 대화와 완전히 별개다(테이블, LLM 상태 모두 섞지 않는다). 설계: `docs/superpowers/specs/2026-12-16-family-chat-design.md`.
- 테이블(앱이 시작할 때 생성, `CHAT_DB_DSN`, 비우면 메모리): `chat_users`(email, first_seen, last_seen), `rooms`(id, pair_key unique), `room_members`(room_id, email), `room_messages`(id, room_id, sender, content, blocks, used_tools, ran_by, created_at). 코드: `app/rooms/`(store, store_pg, service).
- 사람 목록은 하모하모에 한 번이라도 들어온 사람이다(방 API를 부를 때 `chat_users`에 기록하고, 앱은 열 때 `/people`을 부른다). 이름은 email의 `@` 앞. 같은 두 사람의 방은 하나뿐이다.
- API(`app/api/rooms.py`, 주인은 X-Forwarded-Email, 없으면 401, 참여자가 아닌 방은 404): `GET /people`, `POST /rooms {with}`(목록에 없는 사람이면 404), `GET /rooms/{id}/messages?after=<id>`, `POST /rooms/{id}/messages {text}`(1~2000자).
- 가족 관문 `app/family.py`: `is_family(email)`가 유일한 판단 지점이고 지금은 늘 참이다. `FAMILY_TOOLS`(card_payments, climate, receipt_query)는 `ToolRegistry.run`에서 실행 전에 `may_see_family_data`를 지난다. AI 대화는 요청한 사람, 사람 방은 방의 모든 참여자가 가족이어야 한다. 아니면 막는다. 안내는 방에서는 "이 방에서는 가족 데이터를 볼 수 없어요.", AI 대화에서는 "가족만 볼 수 있는 데이터예요."다.
- 방 명령어: `/`로 시작하면 보낸 글을 저장하고 `run_room_command`로 실행해 "하모하모" 메시지(`ran_by`=보낸 사람)로 저장한다. LLM을 부르지 않고 AI 대화 상태에 넣지 않는다. 허용은 `ROOM_COMMANDS`(`/가계부`, `/온습도`, `/조회`)와 `/도움말`(방용 목록). `/모자이크`, `/영수증`은 "이 명령어는 하모하모 대화에서만 써요."로 막는다. 없는 명령어와 틀린 인자도 같은 규칙으로 안내가 방에 남는다. 방에서 AI 자유 질문은 없다.
- 화면: 사이드바 위 하모하모/사람 탭, `RoomView`(`web/src/rooms.js`). 열어 둔 동안 3초마다(`ROOM_POLL_MS`) 마지막 id 뒤의 글만 받아 오고, `document.hidden`이면 쉰다. 사진 첨부와 공유 링크 버튼은 방에 없다.
- 아직 없음: 알림(Web Push, 나중에), 안 읽음·읽음 표시, 사진·파일, 메시지 수정·삭제, 가족 관리(`is_family`만 바꾸면 된다). 공유 pg에 백업이 없는 점은 같다.

### 4단계: 배포
- 이 세션은 클러스터를 직접 바꾸지 않는다. Dockerfile과 이미지 빌드까지만 하고, 배포는 gitops 세션에 요청한다.
- 채팅 주소: **https://chat.hahamomo.com** (2026-12-11 사용자 결정, blur-util 세션에서 전달).
- 배포 요청에 함께 넣을 것:
  - 채팅 화면은 blur처럼 oauth2-proxy와 Keycloak 로그인 뒤에 둔다. 그래야 `X-Forwarded-Email`을 `X-Agent-User`로 넘길 수 있다(원칙 4).
  - 브라우저 로그인용 Keycloak 클라이언트 `chat`을 새로 만든다. 서비스 계정용 `dev-agent` 클라이언트와는 따로다.
  - 채팅에 들어올 수 있는 그룹을 정한다(배포 요청 전에 사용자에게 확인).
  - Gemini 키(`GOOGLE_API_KEY`)와 `dev-agent-oidc` client secret을 dev-agent ns에 봉인한다.
- 앱 환경변수(`app/config.py`). 주소나 secret이 비어 있는 도구는 등록하지 않는다(시작 로그 `registered tools`).
  - `GOOGLE_API_KEY`(Secret), `GEMINI_MODELS`(쉼표 목록, 한도가 찬 모델은 건너뜀. 기본 3.5-flash → 3.1-flash-lite → 2.5-flash → 2.5-flash-lite)
  - `AGENT_CLIENT_SECRET`(Secret `dev-agent-oidc`의 `client-secret`), `KEYCLOAK_TOKEN_URL`(기본 homelab realm), `AGENT_CLIENT_ID`(기본 dev-agent)
  - `BLUR_URL=http://blur.blur.svc`, `CLIMATE_URL=http://room-climate-web.room-climate.svc`, `RECEIPT_URL`(receipt-ocr 배포 뒤)
  - `RECEIPTS_DSN`: `postgresql://receipts_ro:<비밀번호>@pg-rw.postgres.svc:5432/receipts` (비밀번호는 Secret). statement_timeout은 앱이 접속 옵션으로도 건다.
- 화면 블록 형태(link, table, chart)는 `app/tools/blocks.py`에 정의돼 있다. 3단계 화면이 이걸 그린다.

## SQL 안전장치 (receipt_query)

- DB 계정은 읽기 전용 role `receipts_ro`를 쓴다. role 기본값으로 statement_timeout 5s가 걸린다.
- 조회할 수 있는 것은 receipt-ocr이 만든 뷰 두 개뿐이다(receipt-ocr `src/db.py`). 원본 테이블 권한은 없다.
  - `my_receipts(id, store, date, time, total, confirmed_at)`
  - `my_receipt_items(receipt_id, line_no, name, qty, unit_price, amount, store, date)`
  - 금액 단위는 원이다. date는 영수증에 찍힌 날짜다.
- Gemini에는 질문과 스키마 설명(뷰 이름, 컬럼, 의미)만 준다. 데이터 행은 주지 않는다.
- 생성된 SQL은 실행 전에 검사한다.
  - 문장이 하나인지
  - SELECT 또는 WITH ... SELECT로 시작하는지
  - 허용된 뷰만 참조하는지
  - `set_config`, `pg_settings`를 쓰지 않는지
- 실행 순서는 이렇다. 사용자 email은 bind 파라미터를 쓸 수 없으니 `psycopg.sql.Literal`로 넣는다.
  ```sql
  BEGIN READ ONLY;
  SET LOCAL app.email = '<사용자 email>';
  <LLM이 만든 SELECT>;
  ROLLBACK;
  ```
  - 세션 변수 이름은 `app.email`이다. `app.user`는 `user`가 예약어라 문법 오류가 난다.
  - `set_config()` 함수는 receipts DB에서 PUBLIC 실행 권한을 뺐다. 그래서 반드시 SET 문을 쓴다.
- **왜 set_config를 막았나**: 막기 전에는 `SELECT set_config('app.email','남의 email',false), (SELECT count(*) FROM my_receipts)` 같은 문장 하나로 남의 행이 보였다(receipt-ocr에서 재현). 이제는 DB가 막고, 위의 검사는 한 겹 더 두는 장치다.
- 결과는 행 수 상한(예: 200)을 두고 표로 반환한다.

## receipt-ocr 에이전트 API (receipt-ocr PR #1, 2026-12-10 병합 전)

blur-util과 같은 규칙이다.
- 인증: `Authorization: Bearer <서비스 계정 토큰>`과 `X-Agent-User: <사용자 email>`을 붙인다.
- 규칙: 호출자 email이 `RECEIPT_AGENT_PRINCIPAL`이 아니면 403, 기능이 꺼져 있으면 404, X-Agent-User 형식이 틀리면 400.

**POST /api/agent/receipts**
- 요청: multipart `file` 1장. 형식은 .jpg .jpeg .png .webp, 크기는 20MB 이하.
- 응답 201: `{"receiptId", "reviewUrl", "status": "needs_review", "result": {store, date, time, total, items: [{name, qty, unit_price, amount}]}}`

**GET /api/agent/receipts/{id}**
- 응답: 같은 형태. status는 `needs_review` 또는 `confirmed`이고, confirmed면 result가 사람이 고친 값이다.

**에러**: 404(없음, 남의 것, 보관 기간이 지나 지워짐), 413, 415, 422(사진을 읽지 못함). 본문은 `{"detail": "<한국어>"}`.

**보관**: 사진은 압축본만 남는다. 확인 화면에서 "평가 세트에 넣기"를 고른 것만 계속 남고, 나머지는 30일 뒤 지워진다.
- 지워진 뒤에는 GET과 reviewUrl이 모두 404다. 채팅에서는 "30일이 지나 사진이 지워졌어요"라고 안내한다.
- 확인해서 저장한 필드는 DB에 남는다. 그래서 receipt_query로는 계속 조회된다.

**채팅 응답 원칙**
- result를 표로 보여 주고 reviewUrl을 함께 준다. "확인 화면에서 고쳐 저장해야 가계부 조회에 들어가요"라고 안내한다.
- result는 Gemini에 넘기지 않는다.

## room-climate 에이전트 API (room-climate 세션, 2026-12-11)

원본 문서: room-climate 레포 `docs/agent-api.md`(`D:\workspace\room-climate\docs\agent-api.md`). series는 커밋 93629ab, 2026-12-11 기준 배포 요청 중이다.
- 주소: `https://climate.hahamomo.com`. 클러스터 안 주소는 `http://room-climate-web.room-climate.svc/api/agent/...`(Service 포트 80 → oauth2-proxy 4180, gitops 확인 2026-12-11)이다. 클러스터 안에서도 oauth2-proxy 사이드카 포트로 가야 하고 Bearer 토큰을 그대로 보낸다. 앱은 127.0.0.1에서만 들어서 앱 포트로 바로 가는 길은 없다. 토큰 없이 부르면 401이다.
- 인증: `Authorization: Bearer <서비스 계정 토큰>` 하나. `X-Agent-User`는 쓰지 않는다. 401은 토큰 없음이나 틀림, 403은 dev-agent 계정이 아님, 404는 서버에 dev-agent 계정이 설정되지 않음이다.
- 읽기 전용 엔드포인트: `now`, `summary?hours=1~720`, `showers?days=1~30`, `sensors`, `series`. 모든 응답에 `viewUrl`이 있다.

**GET /api/agent/series**
- 파라미터
  - `r`: `30m`, `1h`, `3h`, `6h`, `24h`(기본), `7d`, `30d`
  - `from`/`to`: `YYYY-MM-DD`(KST, to 포함) 또는 RFC 3339. `r`보다 우선한다. 최대 3년이다.
  - `sensors`: 쉼표로 구분한 위치 이름이나 MAC. 섞어도 된다. 빼면 전부다.
  - `outdoor=0`: 바깥 날씨를 뺀다.
- 응답: `{"from","to","bucket","sensors":[{"id","name","location","points":[{"t","temp","humidity"}]}],"outdoor":[{"t","temp","humidity"}],"viewUrl"}`
  - 선 하나가 방 하나다. 최대 약 400점이고, 400분을 넘는 기간은 구간 평균이다(`bucket` 예: 24h `4m`, 7d `26m`, 30d `109m`, 짧으면 `raw`).
  - 시각은 모두 +09:00이다. 값이 없는 구간은 점이 없다.
  - `sensors`를 빼면 값도 없고 지금 놓인 센서도 없는 선은 빠진다(b01b0d2부터). `sensors=`로 직접 고른 이름은 값이 없어도 `points: []`로 나온다. 화면은 빈 선을 "이 기간에 값이 없어요"로 보여 준다.
  - `temp`는 °C, `humidity`는 %다.
- 에러: 400 `bad range: ...`, `unknown sensor: <값>`. 500은 DB 오류다.

**채팅 응답 원칙**: series는 차트 블록으로, now와 summary는 표로 보여 주고 viewUrl을 링크 카드로 함께 준다. 숫자 해석(결로 위험 등)이 필요하면 now와 summary의 요약값만 Gemini에 넘긴다. 시계열 점은 넘기지 않는다.

## blur-util 에이전트 API (blur-util 세션 확정, 2026-12-10)

blur-util 쪽 구현은 PR https://github.com/snail-bride/blur-util/pull/3 로 올라갔다(2026-12-10 기준 병합 전).
- `/api/agent/*`는 에이전트 전용이다. 서비스 계정이 아닌 로그인 사용자가 부르면 403 "에이전트만 쓸 수 있어요"가 난다.
- multipart 필드 이름은 `file`과 `files`를 모두 받는다.
- 상태 조회(GET)는 job 활동으로 치지 않는다. 폴링해도 수명이 늘지 않는다.
주소는 클러스터 안에서 `http://blur.blur.svc`이고, `Authorization: Bearer <서비스 계정 토큰>`과 `X-Agent-User: <사용자 email>`을 붙인다.

**POST /api/agent/jobs**
- 요청: multipart/form-data, `file` 파트 1개 이상. 옵션 필드는 없다.
- 파일 이름에 확장자가 꼭 있어야 한다. 이름 없이 온 파일(텔레그램 등)은 MIME으로 이름을 붙여 보낸다.
- 동작: job을 만들고 자동 검출까지만 한다.
- 응답 201: `{"jobId", "reviewUrl", "files": [{"id","name","kind":"photo|video","status"}], "rejected": [{"name","reason"}]}`

**GET /api/agent/jobs/{id}**
- 응답 200: `{"jobId","reviewUrl","status","files":[{"id","name","kind","status","detections": n|null}]}`
- 파일 status: `queued`, `detecting`, `needs_review`(사진, 확인 전), `reviewed`(사진, 확인함), `ready`(동영상, 자동 블러 완료), `saved`, `failed`
- job status: `processing`, `needs_review`, `failed`, `done`
- 404는 job 없음, 만료, 소유자 다름, 기능 꺼짐을 모두 뜻한다. 채팅에서는 "링크가 만료됐어요, 다시 보내 주세요"로 안내한다. 에이전트 job 수명은 24시간이다.

**형식, 상한, 에러**
- 사진: .jpg .jpeg .png .bmp .tif .tiff .webp .heic .heif
- 동영상: .mp4 .avi .mov .mkv .wmv .m4v
- 상한: 파일당 2GiB, 요청당 6GiB, 동영상 10분
- 에러 본문: `{"detail": "<한국어, 사용자에게 그대로 보여도 됨>"}`. 전부 거절되면 `rejected`도 함께 온다. 일부만 거절되면 201에 `rejected`가 담긴다.
- 상태 코드: 400(형식, X-Agent-User 문제), 401, 404, 413(크기), 415(형식), 422(영상 길이, 손상), 507(서버 공간)

**채팅 응답 원칙 (2026-12-11 바뀜, 사용자 요청)**: 사진은 검출이 끝날 때까지 폴링하고(1.5초 간격, 최대 90초), 모자이크 미리보기를 채팅에 바로 보여 준다. 확인 화면은 "편집하기" 링크로만 간다. 동영상은 링크로 둔다.
- 미리보기 API: `GET /api/agent/jobs/{jobId}/files/{fileId}/preview` (blur-util PR #6). image/jpeg, 긴 변 1600px. 404는 없음·남의 것·만료, 409는 검출 전.
- dev-agent는 `GET /blur/jobs/{jobId}/files/{fileId}/preview`로 받아 로그인한 본인에게만 내보낸다. 저장하지 않고 `Cache-Control: no-store`. `X-Review-Status` 헤더로 화면이 "자동 모자이크(확인 전)"/"확인됨"을 표시한다.
- 작업은 마지막 활동 24시간 뒤 지워진다. 그 뒤 기록의 사진은 "만료됐어요"로 보인다.

## 인프라 현황 (gitops 세션, 2026-12-10, 배포됨: gitops main 6b4333e)

실제 서비스 계정 토큰으로 확인을 마쳤다(2026-12-10 02:26 UTC).
- 토큰 클레임
  - aud `["dev-agent","account"]`
  - email `dev-agent@agents.hahamomo.com`, email_verified true
  - groups `["blur-users"]`
- 결과
  - 이 토큰으로 blur를 부르면 oauth2-proxy를 통과한다.
  - 앱에는 `X-Forwarded-Email=dev-agent@agents.hahamomo.com`이 넘어간다.
  - 토큰이 없거나 가짜 토큰이면 401이다.
  - statement_timeout 5s를 receipts_ro role에 걸었다.
- 배포를 요청할 때 각 앱의 namespace를 적는다. gitops가 그 ns에 다음 시크릿을 봉인한다.
  - `dev-agent-oidc` (client-secret)
  - receipts DB 비밀번호 사본

- Keycloak issuer: `https://keycloak.hahamomo.com/realms/homelab`. client `dev-agent`는 사용자가 직접 만든다(gitops `docs/keycloak-setup.md` 10절).
- 서비스 계정 토큰: `client_credentials`로 받는다. 토큰에 다음이 있어야 한다.
  - `aud`에 `dev-agent`
  - `email=dev-agent@agents.hahamomo.com`, `email_verified=true`
  - `groups`에 `blur-users`
- client secret은 dev-agent ns에 Secret `dev-agent-oidc`(키 `client-secret`)로 봉인한다. ns는 배포 요청 때 정한다.
- oauth2-proxy 동작
  - 검증에 실패한 토큰은 "세션 없음"으로 처리돼 /api/ 아래에서 401이 난다.
  - 그룹이 없으면 403이다.
  - 401이 나면 토큰의 aud, email, iss부터 본다.
- DB: `pg-rw.postgres.svc:5432/receipts`, 읽기 전용 role `receipts_ro`. DSN에 `options=-c statement_timeout=5000`을 꼭 넣는다. role 기본값으로 거는 timeout은 배포 뒤 사용자가 수동으로 설정하므로, 없을 수 있다고 보고 DSN에서도 건다. 앱 쪽 비밀번호 Secret 이름과 키는 배포 요청 때 정한다.

## 대기 중 (다른 세션에서 오는 것)

- blur-util 세션: 위 API 구현(사용자 승인 대기)
- gitops 세션: 인증과 DB 준비는 끝났다. dev-agent 이미지가 나오면 배포를 요청한다(ns, Secret 이름 명시).
- receipt-ocr 세션: 확인된 영수증의 DB 스키마와 뷰, 에이전트용 대리 사용자 처리.

## ledger 카드 결제 (2026-12-16)

- 사용자 결정: 첫 화면의 `/조회 가게별` 버튼을 `/가계부`로 바꾼다. `/조회 가게별` 명령어는 영수증용으로 남긴다. `/가계부` 기본 기간은 최근 1주다.
- 도구 `card_payments`(`app/tools/card_payments.py`). ledger API를 만들지 않고 영수증 조회처럼 DB를 읽는다. 모델이 SQL을 쓰지 않고, 우리가 쓴 SELECT에 일수만 bind로 넣는다.
- DB: `pg-rw.postgres.svc:5432/card`. 읽기 전용 role이 ledger 마이그레이션 004의 뷰 `agent_card_tx`만 SELECT한다. 알림 원문(`raw_event`)은 볼 수 없다. 설정 `LEDGER_DSN`(비우면 도구를 등록하지 않는다).
- 집 공용 데이터라 사용자 범위를 걸지 않는다. 결제 행은 표로만, 모델에는 건수와 합계만 준다.
- ledger 파서가 아직 없어 `card_tx`가 비어 있다. 파서가 생기기 전까지는 "카드 결제가 없어요"로 나온다.
- 2026-12-16 사용자 결정: 입력창 빠른 버튼은 온습도, 가계부(최근 1주), 이번 달 합계(`/가계부 이번달`, 한국 시간 1일 0시부터)다. 모자이크와 영수증 정리는 사용자 혼자 쓰므로 버튼에서 빼고 명령어로만 쓴다. `/조회 이번달`(영수증) 명령어는 남긴다.
