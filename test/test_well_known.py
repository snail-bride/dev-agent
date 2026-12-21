"""/.well-known/assetlinks.json: 앱(TWA)이 주소창 없이 열리게 하는 Digital Asset Links. 로그인 없이 읽힌다."""
import mimetypes

from starlette.testclient import TestClient

from app.config import settings
from app.main import app


def test_assetlinks_lists_fingerprints(monkeypatch):
    monkeypatch.setattr(settings, "twa_cert_sha256", " aa:bb:cc , DD:EE:FF ")
    r = TestClient(app).get("/.well-known/assetlinks.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": "com.hahamomo.hamohamo",
                   "sha256_cert_fingerprints": ["AA:BB:CC", "DD:EE:FF"]},
    }]


def test_assetlinks_404_when_unset(monkeypatch):
    monkeypatch.setattr(settings, "twa_cert_sha256", None)
    assert TestClient(app).get("/.well-known/assetlinks.json").status_code == 404


def test_manifest_mime():
    import app.main  # noqa: F401  등록은 앱을 불러올 때 한다
    assert mimetypes.guess_type("x.webmanifest")[0] == "application/manifest+json"
