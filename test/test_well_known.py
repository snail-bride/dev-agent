"""TWA를 폐기했다(2026-12-21). /.well-known/assetlinks.json은 더 내보내지 않는다."""
from fastapi.testclient import TestClient

from app.main import app


def test_assetlinks_not_served():
    assert TestClient(app).get("/.well-known/assetlinks.json").status_code == 404


def test_twa_cert_setting_removed():
    from app.config import Settings
    assert "twa_cert_sha256" not in Settings.model_fields
