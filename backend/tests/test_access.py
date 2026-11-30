"""The API is open: no access code. Every /api endpoint answers without one, the hosted (cross-site) frontend
can call it through CORS, and petitions and documents are still never cached."""
import pytest
from fastapi.testclient import TestClient

from app import config, main

client = TestClient(main.app)
SITE = "https://petition-copilot.vercel.app"


@pytest.fixture(autouse=True)
def local(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    monkeypatch.setattr(config, "PETITION_DB", str(tmp_path / "p.db"))


def test_no_access_code_setting_remains():
    assert not hasattr(config, "ACCESS_CODE")


def test_the_api_works_without_a_code_and_petitions_are_kept():
    assert client.get("/api/config").status_code == 200
    s = {"X-Petition-Session": "a" * 43}  # saved petitions need the browser's session (not an access code)
    assert client.get("/api/petitions", headers=s).status_code == 200
    p = client.post("/api/petitions", headers=s, json={"status": "draft", "data": {
        "fields": {"full_name": {"value": "ರವಿ ಕುಮಾರ್"}, "phone": {"value": "9844567890"}}}}).json()
    got = client.get(f"/api/petitions/{p['id']}", headers=s)
    assert got.status_code == 200 and got.json()["data"]["fields"]["phone"]["value"] == "9844567890"
    assert got.headers["cache-control"] == "no-store"  # personal details are never cached
    assert client.delete(f"/api/petitions/{p['id']}", headers=s).status_code == 200


def test_a_stale_access_code_header_is_simply_ignored():
    # browsers that entered the code earlier may still send it (old cached app): nothing breaks
    assert client.get("/api/config", headers={"X-Access-Code": "old"}).status_code == 200


def test_health_check_is_open():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_cross_site_app_can_call_the_api(monkeypatch):
    monkeypatch.setattr(main.app, "middleware_stack", None)  # rebuilt with the test origin below
    from fastapi.middleware.cors import CORSMiddleware
    for m in main.app.user_middleware:
        if m.cls is CORSMiddleware:
            monkeypatch.setitem(m.kwargs, "allow_origins", [SITE])
    pre = client.options("/api/petitions", headers={"Origin": SITE, "Access-Control-Request-Method": "POST",
                                                    "Access-Control-Request-Headers": "content-type, x-petition-session"})
    assert pre.status_code == 200 and pre.headers.get("access-control-allow-origin") == SITE
    r = client.get("/api/config", headers={"Origin": SITE})
    assert r.status_code == 200 and r.headers.get("access-control-allow-origin") == SITE
    other = client.options("/api/config", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert other.headers.get("access-control-allow-origin") is None  # other sites' pages cannot use the API
    monkeypatch.setattr(main.app, "middleware_stack", None)
