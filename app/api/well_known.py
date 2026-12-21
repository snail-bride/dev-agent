"""/.well-known/assetlinks.json: 하모하모 앱(TWA)이 이 사이트를 주소창 없이 열 수 있다는 증명.

Google 검증기가 로그인 없이 가져가야 해서 oauth2-proxy에서 이 경로만 로그인을 건너뛴다(gitops).
그래서 이 경로는 X-Forwarded-Email을 보지 않고, 공개해도 되는 것(패키지 이름, 서명 인증서 지문)만 내보낸다.
"""
from fastapi import APIRouter, HTTPException

from app.config import settings

router = APIRouter()

PACKAGE = "com.hahamomo.hamohamo"


@router.get("/.well-known/assetlinks.json", include_in_schema=False)
async def assetlinks() -> list[dict]:
    prints = [p.strip().upper() for p in (settings.twa_cert_sha256 or "").split(",") if p.strip()]
    if not prints:
        raise HTTPException(status_code=404, detail="Not Found")
    return [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": PACKAGE, "sha256_cert_fingerprints": prints},
    }]
