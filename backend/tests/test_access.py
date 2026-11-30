"""Access code for a publicly hosted API (ACCESS_CODE): the saved petitions hold personal details and have no
other login, so with the code set nothing under /api answers without it, except the plain health check that
the hosting platform uses. Without the code (local use) everything is open, as before."""
import pytest
from fastapi.testclient import TestClient

from app import config, main

client = TestClient(main.app)
CODE = "test-code-0123456789abcdef"
SITE = "https://petition-copilot.vercel.app"


@pytest.fixture(autouse=True)
def protected(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ACCESS_CODE", CODE)
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    monkeypatch.setattr(config, "PETITION_DB", str(tmp_path / "p.db"))


def test_everything_needs_the_code():
    for method, path, body in [("get", "/api/config", None), ("get", "/api/petitions", None),
                               ("get", "/api/petitions/abc", None), ("delete", "/api/petitions/abc", None),
                               ("post", "/api/petitions", {"status": "draft", "data": {}}),
                               ("post", "/api/extract", {"doc_type": "govt_application", "language": "en", "utterance": "x"}),
                               ("post", "/api/pdf", {}), ("post", "/api/voice/language", {}),
                               ("get", "/api/health?deep=1", None)]:  # the deep check calls the AI service
        r = getattr(client, method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 401, (method, path)
        assert r.json()["detail"]["code"] == "ACCESS_REQUIRED"
        r = getattr(client, method)(path, headers={"X-Access-Code": "wrong"}, **({"json": body} if body is not None else {}))
        assert r.status_code == 401, (method, path)


def test_with_the_code_the_api_works_and_petitions_are_kept():
    h = {"X-Access-Code": CODE}
    assert client.get("/api/config", headers=h).status_code == 200
    p = client.post("/api/petitions", headers=h, json={"status": "draft", "data": {
        "fields": {"full_name": {"value": "ರವಿ ಕುಮಾರ್"}, "phone": {"value": "9844567890"}}}}).json()
    got = client.get(f"/api/petitions/{p['id']}", headers=h)
    assert got.status_code == 200 and got.json()["data"]["fields"]["phone"]["value"] == "9844567890"
    assert got.headers["cache-control"] == "no-store"  # personal details are never cached
    assert client.delete(f"/api/petitions/{p['id']}", headers=h).status_code == 200


def test_platform_health_check_is_open_and_reveals_nothing():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert CODE not in r.text


def test_cross_site_app_can_send_the_code_and_read_a_refusal(monkeypatch):
    monkeypatch.setattr(main.app, "middleware_stack", None)  # rebuilt with the test origin below
    from fastapi.middleware.cors import CORSMiddleware
    for m in main.app.user_middleware:
        if m.cls is CORSMiddleware:
            monkeypatch.setitem(m.kwargs, "allow_origins", [SITE])
    pre = client.options("/api/config", headers={"Origin": SITE, "Access-Control-Request-Method": "GET",
                                                 "Access-Control-Request-Headers": "x-access-code"})
    assert pre.status_code == 200 and "x-access-code" in pre.headers["access-control-allow-headers"].lower()
    refused = client.get("/api/config", headers={"Origin": SITE})
    assert refused.status_code == 401 and refused.headers.get("access-control-allow-origin") == SITE
    other = client.options("/api/config", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert other.headers.get("access-control-allow-origin") is None  # other sites' pages cannot use the API
    monkeypatch.setattr(main.app, "middleware_stack", None)


def test_without_a_code_nothing_changes(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_CODE", "")
    assert client.get("/api/config").status_code == 200
    assert client.get("/api/petitions").status_code == 200
