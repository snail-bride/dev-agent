# 하모하모 (안드로이드 앱)

chat.hahamomo.com을 Chrome 엔진으로 주소창 없이 여는 얇은 앱(Trusted Web Activity)이다. 화면과 기능은 웹 그대로라 웹을 배포하면 앱도 바뀐다. APK는 아이콘, 이름, 주소가 바뀔 때만 새로 낸다. 앱 안 업데이트 버튼은 없다.

설계: `docs/superpowers/specs/2026-12-20-hamohamo-app-design.md`

| 항목 | 값 |
|---|---|
| 패키지 | `com.hahamomo.hamohamo` (바꾸면 새 앱이 된다. 서버 assetlinks의 package_name과 같아야 한다) |
| 시작 주소 | `https://chat.hahamomo.com/` |
| 브라우저 | Chrome 고정(`LAUNCHING_BROWSER`). Chrome이 없으면 안내만 띄우고 닫힌다 |
| 알림 | 알림 위임(`DelegationService`): Web Push가 하모하모 앱 알림으로 뜬다 |
| 아이콘 | `web/public/icons/`에서 만든 것(런처, 적응형 앞면, 알림 작은 아이콘) |

코드는 `LauncherActivity.kt` 하나(Chrome 확인)와 `AndroidManifest.xml`이 전부다.

## 빌드

`android/`가 바뀐 채로 `main`에 푸시하면 CI(`.github/workflows/android.yml`)가 서명한 APK를 만들고 배포 이미지 `ghcr.io/snail-bride/hamohamo-dist:sha-<7자리>`를 푸시한다. PR에서는 빌드와 검사만 한다. PC에는 안드로이드 SDK가 없어서 CI에서만 빌드한다.

```
gh run download $(gh run list --workflow android.yml --limit 1 --json databaseId -q '.[0].databaseId') -n hamohamo-apk
```

- 서명 키: 레포 시크릿 `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, alias `hamohamo`. 원본은 사용자 PC `C:\Users\theki\.hamohamo\`(`release.jks`, `password.txt`). **지우지 않는다.** 키가 바뀌면 업데이트 설치가 안 되고, assetlinks 지문도 바꿔야 한다. 하모수집 키와는 다른 키다(2026-12-21, 한쪽이 새도 다른 앱 업데이트가 위험해지지 않게).
- 서명 인증서 SHA-256(공개 정보, 서버 설정 `TWA_CERT_SHA256`): `94:88:C5:A1:C6:E6:12:C8:F0:E6:2A:95:48:B3:1E:13:AA:4C:2E:E3:AF:7C:CC:E6:3B:F0:7D:2B:D8:50:22:51`
  확인: `keytool -J-Duser.language=en -list -v -keystore C:\Users\theki\.hamohamo\release.jks` (한국어 로캘에서는 keytool이 오류를 낸다)

## 설치

1. 휴대폰(집 LAN 또는 Tailscale)에서 `https://apps.hahamomo.com/hamohamo/hamohamo.apk`를 받아 연다. 막히면 하모수집 README의 "설치" 절(알 수 없는 앱 허용, 삼성 자동 차단, Play 프로텍트)을 따른다.
2. 아이콘을 누르면 처음 한 번 Keycloak 로그인 화면(주소창 보임)이 나온다. 로그인 뒤에는 주소창 없이 열려야 한다. **주소창이 계속 보이면** assetlinks 검증이 안 된 것이다: `https://chat.hahamomo.com/.well-known/assetlinks.json`이 로그인 없이 열리는지, 지문이 위 값과 같은지 본다.
3. 왼쪽 메뉴 맨 아래 "🔔 알림" → "이 기기에서 알림 켜기" → 알림 권한 허용. 종류별(답 완료, 가족 채팅, 카드 결제) 켜기/끄기는 사람 단위라 다른 기기에도 같이 적용된다.
