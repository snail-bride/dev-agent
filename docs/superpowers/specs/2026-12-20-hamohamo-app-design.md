# 하모하모 안드로이드 앱과 알림 설계 (2026-12-20)

## 2026-12-21 변경: TWA 앱 폐기, Chrome 앱 설치(WebAPK)로

사용자가 TWA 앱(`android/`, APK)을 폐기했다. 이 문서의 나머지 TWA 내용(1절, assetlinks, `/hamohamo/` 배포)은 기록으로만 남긴다.

- **이유:** APK를 깔 때마다 "출처를 알 수 없음" 경고가 뜨고, 자동 차단 설정을 바꿔야 해서 번거로웠다(사용자 말). 휴대폰에서 Chrome 메뉴의 "앱 설치"(WebAPK)로 써 보니 잘 됐다("잘 되는 것 같다, 폐기하자").
- **지운 것:**
  - dev-agent 레포: `android/`, CI `android.yml`(`hamohamo-dist` 이미지), 서버의 `/.well-known/assetlinks.json`과 `TWA_CERT_SHA256`
  - gitops: apps-web의 `/hamohamo` 경로와 `hamohamo-dist`, oauth2-proxy의 assetlinks 로그인 건너뛰기(gitops `884fd7c`). 로그인 없이 열리는 경로는 이 설계 전과 같아진다(`/health`, 공유 링크, `/assets/`).
- **남긴 것:** 알림 서버 전부(구독, 보내기, 카드 감시)와 웹의 manifest, `sw.js`, 아이콘, 알림 설정 화면. Chrome 앱이 그대로 쓴다. 알림은 Chrome 앱 이름으로 뜬다.

## 왜

사용자는 하모하모(chat.hahamomo.com)를 **알림으로 받고, 홈 화면 아이콘으로 바로 켜고** 싶어 한다(사용자 말).

- ledger의 카드 알림 수집 앱에 채팅을 넣지 않고 **앱을 따로 만든다.** 수집 앱은 휴대폰의 모든 알림을 읽는 권한을 가지므로 같이 묶지 않는다(사용자: "묶으면 안 되겠네"). 2026-12-20에 이름도 정리했다. 새 앱이 **하모하모**이고, 수집 앱은 **하모수집**으로 바꿨다(ledger `cf86a64`, 패키지 `com.hahamomo.cardrelay` 그대로).
- 2026-12-12의 "APK 없이 PWA만" 결정은 이 설계로 바뀐다.
- 카드 결제 알림이 필요한 이유(사용자 말): 아내가 사용자 명의 카드를 쓴다. 승인 알림은 사용자 휴대폰에만 와서, 아내는 얼마 썼는지 보려면 인터넷을 켜고 찾아봐야 한다. 한국에서는 영수증을 잘 받지 않고 카드 알림으로 금액을 확인하는데, 아내는 그 알림을 못 받는다.

## 목표

1. 홈 화면의 **하모하모** 아이콘을 누르면 주소창 없이 채팅 화면이 바로 열린다.
2. 알림 세 종류를 받는다. 종류마다 받을지 사람이 고른다.
   - **답 완료:** 내가 보낸 질문의 답이 끝났다. **질문을 보낸 기기에만** 보낸다(사용자 결정 2026-12-20: PC로 물었는데 휴대폰이 울리지 않게). 그 대화를 지금 보고 있으면 띄우지 않는다.
   - **가족 채팅 메시지:** 사람끼리 채팅(설계 `2026-12-16-family-chat-design.md`, PR #4로 main에 병합됨)에서 상대가 보낸 메시지. 그 방을 **어느 기기에서든** 지금 보고 있으면 보내지 않는다(사용자 결정 2026-12-20: PC로 대화하는 동안 휴대폰이 울리지 않게).
   - **카드 결제:** 결제가 ledger 서버에 들어오면 바로(약 10~20초 안). 가족이면 누구나 받을 수 있고, **자기 결제는 받지 않는다.**
3. 알림을 누르면 해당 화면이 열린다(답 완료는 그 대화, 가족 채팅은 그 방, 카드 결제는 첫 화면).

## 하지 않는 것

- 채팅 화면을 앱으로 새로 그리기. 화면은 지금 웹 그대로다.
- 앱 안 업데이트 버튼(하모수집의 Updater). APK는 거의 바뀌지 않는다. *(Claude 판단: 화면과 기능은 웹 배포로 바뀌고, APK는 아이콘·이름·주소가 바뀔 때만 새로 낸다. 그때는 apps.hahamomo.com에서 받아 다시 설치한다.)*
- 휴대폰별 수집 토큰과 결제 주인(owner) 칸. 하모수집은 당분간 아내 휴대폰에 깔지 않는다(사용자 결정). 지금 결제는 모두 사용자 것이다.
- 안 읽음 표시, 알림 묶기, 조용한 시간.
- 스토어 배포, FCM(Firebase), ntfy.

## 실패로 보는 것

- 알림이 두 번 오거나, 내 결제가 나에게 오거나, 오래된 결제(다시 파싱, 마이그레이션)로 알림이 쏟아지는 것.
- 카드 알림 기능 때문에 ledger의 "결제를 빠짐없이 쌓기"가 dev-agent 상태에 영향을 받는 것.
- 로그인 없이 열리는 경로가 `assetlinks.json` 말고 더 생기는 것.

## 기준 코드

- 계획과 구현은 원격 main `b5c8eda`(가족 채팅 PR #4 병합) 위에서 한다. `app/rooms/`, `app/family.py`, `web/src/components/RoomView.jsx`, 사이드바 탭(하모하모/사람)이 있다.
- 2026-12-12에 하다 만 PWA 작업이 브랜치 `pwa-install`(워크트리 `.claude/worktrees/chat-per-conversation-pending`, 커밋 안 됨)에 있다: `web/public/manifest.webmanifest`, `web/public/sw.js`(push, notificationclick), 아이콘 3개(`icons/icon-192.png`, `icon-512.png`, `maskable-512.png`), `app/main.py`의 `.webmanifest` MIME 등록. **이것을 가져와 쓴다.** 아이콘도 새로 만들지 않는다.

## 방식 (사용자 선택: 1)

| | 방식 | 판단 |
|---|---|---|
| **1** | **TWA**: chat.hahamomo.com을 Chrome 엔진으로 전체 화면에 띄우는 얇은 앱 + Web Push | **선택.** 로그인(Keycloak 쿠키), 사진 업로드, Web Push가 Chrome 그대로 동작한다. 웹을 고치면 앱 업데이트 없이 반영된다. 서버 쪽 Web Push 작업은 PWA와 같다 |
| 2 | WebView 앱 + 자체 푸시(ntfy/FCM) | 앱 안에서 따로 로그인하고, 파일 선택을 따로 붙이고, 푸시 서버를 새로 만들어야 한다 |
| 3 | 네이티브 채팅 화면 | 화면을 두 벌 유지해야 한다. 원하는 두 가지(알림, 홈 화면)에 비해 너무 크다 |

ledger 앱에도 TWA를 쓸 수 없는 이유: 수집 앱의 핵심(다른 앱 알림 읽기, 백그라운드 큐)은 휴대폰에서만 할 수 있다. 하모하모는 일이 전부 서버에 있다.

## 정한 것

### 1. 안드로이드 앱 *(Claude 판단, 사용자가 정한 것: 이름 하모하모, 하모수집과 분리)*

- 코드는 `dev-agent/android/`에 둔다(ledger의 `android/`와 같은 구성). Kotlin, Gradle. `com.google.androidbrowserhelper:androidbrowserhelper`의 `LauncherActivity`를 쓰고 우리 코드는 거의 없다.
- 패키지 이름 `com.hahamomo.hamohamo`. 시작 주소 `https://chat.hahamomo.com/`, 범위는 그 도메인 전체.
- **Chrome으로 고정한다.** 기본 브라우저가 삼성 인터넷처럼 TWA를 지원하는 다른 브라우저면 그쪽으로 뜨고, 로그인 쿠키와 푸시 구독이 Chrome과 갈라진다(알림을 누르면 다른 브라우저가 열리거나, 구독이 둘이 되어 알림이 두 번 온다). manifest 메타데이터 `android.support.customtabs.trusted.LAUNCHING_BROWSER`=`com.android.chrome`을 쓰고, 쓰는 라이브러리 버전에 없으면 `LauncherActivity.createTwaLauncher()`를 재정의해 `TwaLauncher(this, "com.android.chrome")`를 돌려준다. Chrome이 없으면 다른 브라우저로 넘어가지 않고 안내가 뜬다. *(검토세션 추천 채택. APK에 들어가는 설정이라 처음부터 넣는다.)*
- 알림 위임(notification delegation)을 켠다. Web Push 알림이 Chrome이 아니라 **하모하모 앱 알림**으로 뜬다. Android 13 이상의 알림 권한 요청은 android-browser-helper의 방식을 따른다.
- 서명 키와 APK 빌드·배포는 하모수집과 같은 방식으로 한다(CI가 APK를 만들고 dist 이미지로 apps.hahamomo.com에 올린다). 세부는 구현 때 ledger 세션에 묻는다. 경로는 `https://apps.hahamomo.com/hamohamo/`.
- Keycloak 로그인 화면(keycloak.hahamomo.com)에서는 주소창이 보인다. 처음 켤 때와 로그인이 끝났을 때만 보이므로 받아들인다. Keycloak 도메인에 assetlinks를 두지 않는다. *(Claude 판단: gitops 요청과 APK 설정을 하나씩 늘리는 값어치가 없다. 나중에 거슬리면 APK와 Keycloak 쪽에 더한다.)*
- 사이트에 `/.well-known/assetlinks.json`을 둔다(패키지 이름 + 서명 인증서 SHA-256). 이 파일은 Google 검증기가 로그인 없이 가져가야 한다. 그래서 **oauth2-proxy에서 이 경로만 로그인을 건너뛰게** gitops 세션에 요청한다. 인증 범위를 넓히는 변경이라 푸시 전에 사용자 확인을 받는다. 파일은 FastAPI가 내보낸다(정적 마운트보다 앞).

### 2. 웹(PWA 기본기)

- `manifest.webmanifest`: 이름 하모하모, 아이콘, `display: standalone`, `start_url: /`. `<link rel="manifest" crossorigin="use-credentials">`로 넣어 로그인 쿠키와 같이 받는다(oauth2-proxy에 막히지 않게, 건너뛰기 경로를 늘리지 않으려고).
- 서비스 워커 `sw.js`(범위 `/`): `push`와 `notificationclick`만 처리한다. 오프라인 캐시는 하지 않는다. *(Claude 판단: 오래된 화면이 남는 문제를 만들지 않는다.)*
- 알림을 눌렀을 때 하모하모 창이 이미 열려 있으면 그 창을 앞으로 가져와 알림의 주소로 옮긴다(`focus()` 후 `navigate(url)`). 없으면 새 창을 연다. 가져온 `sw.js`의 `openFromNotification` TODO는 이렇게 채운다. *(Claude 판단: 창이 여러 개 쌓이지 않게.)*
- **주소로 대화와 방 열기:** `/?c=<conversation_id>`는 그 AI 대화를, `/?room=<room_id>`는 그 사람 방을 연다(알림을 눌렀을 때 여는 주소). 화면이 보는 곳을 바꿀 때 `history.replaceState`로 주소를 맞추는 것은 새로 고침 때 같은 화면을 다시 여는 용도로만 쓴다.
- **"지금 무엇을 보고 있나"는 주소가 아니라 화면에 묻는다.** Chrome 135부터 서비스 워커의 `Client.url`은 문서가 처음 만들어질 때의 주소만 돌려주고 `replaceState`로 바꾼 주소를 무시한다(Firefox, Safari도 같다). 그래서 push를 받으면 서비스 워커가 보이는 창(`visibilityState === 'visible'`)마다 `postMessage`로 묻고, 화면은 `{type: 'conversation', id}`, `{type: 'room', id}`, `{type: 'new'}`, `{type: 'none'}` 중 하나로 답한다. `new`는 **id가 없고 첫 답을 기다리는 중인 새 대화**를 볼 때만이고, 빈 새 대화(기다리는 것 없음)는 `none`이다(`MessageChannel`로 답을 받는다). **1초 안에 답이 없으면 띄운다**(옛 화면, 멈춘 화면). *(검토세션 추천 채택.)*
- **알림 설정 화면:** 사이드바(탭 아래 공통 영역) 아래 ⚙ 같은 곳에 "알림" 칸. [이 기기에서 알림 켜기] 버튼(권한 요청 + 구독 등록)과 종류별 켜기/끄기 세 개(답 완료, 가족 채팅, 카드 결제).

### 3. 서버: 구독과 보내기

- 저장소는 지금 쓰는 `devagent` DB(`CHAT_DB_DSN`). 테이블은 앱이 시작할 때 만든다(지금 방식). Postgres와 메모리 두 구현을 둔다(지금 대화 저장소처럼).
  - `push_subscriptions`: endpoint(고유), 주인 email, 키(p256dh, auth), 만든 시각, 마지막 성공 시각.
  - `push_prefs`: email, 종류, 켜짐. **사람 단위로 저장한다**(기기 단위가 아니다). 행이 없으면 켜짐이다.
  - `push_state`: 카드 확인 위치 같은 작은 값(키, 값).
- API(주인은 `X-Forwarded-Email`, 없으면 401):
  - `GET /push/config`: VAPID 공개 키
  - `POST /push/subscriptions` `{endpoint, keys}`: 등록(같은 endpoint면 주인과 키를 갱신). endpoint는 서버가 나중에 요청을 보내는 주소이므로 **`https`이고 호스트가 알려진 푸시 서비스일 때만 받는다**(`fcm.googleapis.com`, `updates.push.services.mozilla.com`, `*.notify.windows.com`). 아니면 400. *(검토세션 추천 채택: 클러스터 안쪽 주소로 요청을 보내게 만들 수 없게.)* 역슬래시, `@`, 공백, 제어 문자가 든 주소도 거절하고, 푸시 서비스의 리다이렉트는 따라가지 않는다(구현 검토 2026-12-21). `web.push.apple.com`은 뺐다: Safari는 알림을 띄우지 않은 푸시를 세 번 받으면 구독을 지우는데, 우리는 "보고 있으면 띄우지 않는다". Apple 기기를 지원할 때 다시 정한다. *(검토세션 추천 채택, 2026-12-21)*
  - `DELETE /push/subscriptions` `{endpoint}`: 내 것만 지운다
  - `GET /push/prefs`, `PUT /push/prefs` `{kind: bool, ...}`
- 보내기는 `pywebpush`, VAPID 키는 새 Secret(`dev-agent-push`, 키 `vapid-private-key`, `vapid-public-key`)으로 gitops 세션에 만들어 봉인해 달라고 요청한다. 설정 이름 `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_SUBJECT`. `VAPID_SUBJECT`는 **끝에 `/` 없이 정확히** `https://chat.hahamomo.com`(email을 넣으면 보낼 때마다 푸시 서비스로 간다. 끝 `/`, 경로, 포트가 붙으면 `py_vapid`가 보낼 때마다 `VapidException`을 낸다).
- **앱이 시작할 때 VAPID 설정으로 서명을 한 번 해 본다.** 실패하면 오류 로그를 남기고 키가 없을 때와 똑같이 알림 기능 전체를 끈다. `GET /push/config`가 꺼짐을 알려 주고 설정 화면도 꺼진 것을 보여 준다(알림 켜기가 성공하는데 알림이 하나도 안 오는 상태를 막는다).
- `vapid_claims`는 **보낼 때마다 `{"sub": …}`를 새로 만들어** 넘긴다. `pywebpush`가 넘겨받은 dict에 `aud`, `exp`를 채워 넣으므로 하나를 계속 쓰면 다른 푸시 서비스로 가는 요청이 거절된다. 키가 없으면 알림 기능 전체를 끈다(로컬, 테스트).
- 알림 보내기 한 곳(`app/push/` 같은 모듈)에 둔다. `notify(emails, kind, payload)`는 받을 사람 중 그 종류를 끈 사람을 빼고 그 사람들의 모든 구독으로 보낸다(가족 채팅, 카드). 답 완료는 구독 하나로 보내는 길(`notify_endpoint(email, endpoint, kind, payload)` 같은 것)을 쓴다. 푸시 서비스가 404/410을 주면 그 구독을 지운다. 다른 실패는 로그만 남기고 다시 보내지 않는다. **보내기는 답 응답을 늦추지 않게 백그라운드로 돈다.**
- **긴급도와 수명:** `pywebpush`의 `ttl` 기본값은 0이라 받는 기기가 바로 못 받으면 버려진다. 그래서 세 종류 모두 `Urgency: high` 헤더(`webpush()`의 `headers`)를 넣고, TTL은 답 완료와 가족 채팅 24시간, 카드 결제 30분으로 준다(카드는 늦은 결제 규칙과 같은 기준). 가족 채팅은 `Topic: <방 id>`, 답 완료는 `Topic: <대화 id>`를 넣어, 휴대폰이 꺼져 있던 동안 밀린 같은 대상의 알림이 최신 하나로 바뀌게 한다(id는 22자 URL-safe라 Topic 규칙에 맞는다). 카드는 넣지 않는다. *(검토세션 추천 채택.)*
- 페이로드: `{kind, title, body, url, tag}`. `tag`로 같은 대상의 알림이 겹쳐 쌓이지 않게 한다(답 완료는 대화 id, 카드는 결제 id).

### 4. 알림 종류별

**답 완료**
- **질문한 기기로만 보낸다(사용자 결정).** 화면은 이 기기의 구독 endpoint가 있으면 `/agent` 요청에 선택 필드(`push_endpoint`)로 같이 보낸다. 서버는 답을 저장한 뒤(`AgentService.answer`의 `save_turn` 다음) 그 endpoint가 **질문한 사람의 구독이고**, 그 사람이 답 완료를 켰을 때만 그 구독 하나로 보낸다. 필드가 없거나 남의 구독이면 보내지 않는다. 명령어 답도 포함한다.
- 그 기기로는 늘 보낸다. **띄울지는 서비스 워커가 정한다:** 보이는 창이 "그 대화를 보고 있다"(`{type: 'conversation', id: <그 대화>}`)고 답하면 띄우지 않는다.
- 새 대화(첫 질문)라 화면이 아직 id를 모르는 경우: 푸시가 응답보다 먼저 도착할 수 있다. 보이는 창이 `{type: 'new'}`(첫 답을 기다리는 새 대화)로 답하면 띄우지 않는다. 빈 새 대화(`none`)면 띄운다: 대화 A를 기다리다 새 대화 버튼(`handleClear`)을 눌렀을 때 A의 답 알림이 지워지지 않게(휴대폰 폭에서는 사이드바의 못 본 답 표시가 숨겨진다). *(검토세션 추천 채택.)* *(Claude 판단: 새 대화를 보고 있는 동안 온 답은 거의 그 대화의 답이다.)*
- 문구: 제목 "하모하모 답이 왔어요", 내용은 대화 제목과 답 첫 줄(80자 안). 누르면 `/?c=<id>`.

**카드 결제**
- dev-agent 안의 백그라운드 작업이 **10초마다** ledger 뷰 `agent_card_tx`(지금 쓰는 읽기 전용 role)를 읽는다. ledger의 "쌓기" 경로는 dev-agent를 모른다.
- ledger가 뷰에 `id`(bigserial)와 `inserted_at`(card_tx에 새 칸, `DEFAULT now()`)을 더한다(ledger 세션 합의, 마이그레이션 하나, gitops 작업 없음).
- 새 결제 찾기: `id > 마지막으로 본 id`. 동시에 들어온 배치는 커밋 순서가 번호와 어긋날 수 있으므로, 최근 5분(`inserted_at` 기준) 안의 행도 다시 보고 **이미 보낸 id 집합**(메모리, 5분치)으로 거른다(ledger 세션 권고). 마지막 id는 `push_state`에 저장한다.
- **처음 켤 때**(`push_state`에 값이 없을 때) 마지막 id를 그때의 `max(id)`로 잡는다. 옛 결제로 알림이 쏟아지지 않게.
- **보내는 시점에 `inserted_at`이 30분 넘게 지난 행은 보내지 않고** 마지막 id만 넘긴다. dev-agent가 오래 꺼져 있다 켜졌을 때 그동안의 결제가 한꺼번에 나가지 않게. *(검토세션 추천 채택.)*
- **늦게 들어온 결제는 보내지 않는다:** `inserted_at - approved_at`이 30분을 넘으면 뺀다(다시 파싱, 마이그레이션으로 들어온 결제). 토스는 승인 시각 대신 휴대폰이 받은 시각을 쓰므로, 휴대폰 대기열이 오래 밀렸던 결제는 빠질 수 있다. 받아들인다.
- **결제 주인:** 지금은 설정 `CARD_OWNER_EMAIL` 하나(사용자 email). 모든 결제가 그 사람 것이다. 받을 사람은 "구독이 있고, 카드 결제를 켰고, **가족이고(`app/family.py`의 `is_family`)**, 결제 주인이 아닌 사람"이다. *(Claude 판단: 카드 알림은 도구(`ToolRegistry.run`의 가족 관문)를 거치지 않으므로, 받을 사람을 고르는 곳에서 같은 모듈에 묻는다. 가족 판단을 한 곳에 두는 가족 채팅 설계의 원칙을 지킨다. 지금은 늘 참이다.)* 나중에 하모수집을 아내 휴대폰에 깔면 ledger가 뷰에 `owner`(짧은 키)를 더하고, dev-agent 설정에 키와 email의 대응표를 둔다. 바뀌는 곳은 "결제 주인 찾기" 한 함수다.
- 취소: 뷰의 `kind`가 `cancel`이면 "취소"를 붙인다(금액 부호에 기대지 않는다). 지금 ledger 파서는 취소를 만들지 않는다.
- 문구: 제목 "카드 결제", 내용 "스타벅스 4,500원 · 신한"(해외면 외화 금액을 붙인다). 누르면 `/`. 잠금 화면에도 금액이 보인다.
- 파드는 1개라는 지금 전제(`AgentService`의 대화 잠금과 같은 전제)에 기댄다. 2개가 되면 알림이 두 번 간다.
- `LEDGER_DSN`, VAPID 키, `CARD_OWNER_EMAIL` 중 하나라도 없으면 이 작업을 돌리지 않는다(주인이 비면 내 결제가 나에게 가므로).

**가족 채팅 메시지**
- `app/rooms/service.py`의 `RoomService.send`가 저장을 마친 뒤, 보낸 사람을 뺀 참여자에게 보낸다. **`send` 한 번에 알림 하나**다. 명령어를 쳐서 메시지가 2개(보낸 글, 하모하모 결과) 저장돼도 하나만 보낸다. *(Claude 판단: 상대에게 중요한 건 "누가 무엇을 쳤다"이고, 결과는 방을 열면 보인다.)*
- 문구: 제목은 보낸 사람 이름(email의 `@` 앞, 방 화면과 같은 규칙), 내용은 보낸 글(80자 안). 누르면 `/?room=<id>`. `tag`는 방 id.
- **그 글을 보고 있던 사람에게는 보내지 않는다(사용자 결정 2026-12-20, "글 기준 + 쓰는 중 신호").** 알림이 너무 많은 것보다 안 오는 것이 더 나쁜 실패다.
  - 방 화면은 열려 있고 보이는 동안 3초마다 `GET /rooms/{id}/messages?after=<id>`를 부른다(`web/src/components/RoomView.jsx`, 숨겨지면 멈춤). 이 요청에 **쓰는 중 표시**(`active=1`)를 더한다. 화면은 "창에 포커스가 있고(`document.hasFocus()`) 최근 60초 안에 키보드·마우스·터치 입력이 있었을 때"만 붙인다.
  - 서버는 `active=1`인 받아 가기에서 **(방, 사람)마다 받아 간 마지막 메시지 id**를 메모리에 둔다. 표시가 없는 받아 가기는 기록하지 않는다.
  - `send`는 저장을 마친 뒤 바로 보내지 않고, **5초 뒤** 받을 사람을 고른다(백그라운드 작업, `send` 응답을 늦추지 않는다). 그때 "받아 간 마지막 id가 이번 `send`에서 저장한 마지막 메시지 id 이상인 사람"은 뺀다. 나머지 참여자(보낸 사람 제외)에게 보낸다.
  - 그래서 방을 닫은 직후 온 글은 받아 가지 않았으니 알림이 가고, PC에 방을 띄워 둔 채 자리를 비우면 60초 뒤부터는 휴대폰에 알림이 간다.
  - 받아들이는 것: 알림이 약 5초 늦다. 파드 1개 전제라 메모리로 충분하고, 재시작하면 비어서 그동안 알림이 더 갈 수 있다. 5초 기다리는 중에 재시작하면 그 알림은 사라진다.
- 그래도 서비스 워커도 한 번 더 거른다: 보이는 창이 `{type: 'room', id: <그 방>}`으로 답하면 띄우지 않는다.

## 제약

- 단일 파드, 공유 Postgres(백업 없음). 구독과 설정이 사라지면 다시 켜면 된다.
- 앱 컨테이너는 127.0.0.1에서만 듣고 oauth2-proxy만 닿는다. 그대로 둔다.
- 휴대폰은 안드로이드 두 대, Chrome이 깔려 있다(앱은 Chrome으로 고정한다). 집 밖(LTE)에서도 쓴다. chat.hahamomo.com은 공개 도메인이다.
- LLM 호출을 늘리지 않는다(알림은 LLM을 부르지 않는다).

## 다른 세션에 요청할 것

- **ledger 세션:** `card_tx.inserted_at` 추가, `agent_card_tx`에 `id`, `inserted_at` 추가. 서명 키와 APK dist 이미지 방식 안내.
- **gitops 세션:** `/.well-known/assetlinks.json` oauth2-proxy 건너뛰기(사용자 확인 필요), Secret `dev-agent-push` 생성·봉인과 deployment 환경변수(`VAPID_*`, `CARD_OWNER_EMAIL`), apps-web에 `/hamohamo/` 경로, 이미지 배포.

## 빌더에게 맡기는 것

- 스플래시 색(manifest의 `#0d1117`을 따라도 된다)
- 설정 화면의 세부 모양과 문장
- 테이블 컬럼의 정확한 모양, 인덱스
- 서비스 워커 갱신 방식(skipWaiting 등)
- 이미 보낸 id 집합의 정확한 보관 방식
