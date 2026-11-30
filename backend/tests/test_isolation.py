"""Saved petitions are isolated per browser session: two sessions (two users / two devices) never see, open,
change or delete each other's petitions, and nothing reveals that the other's petitions exist."""
import hashlib
import secrets
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config, main


def session_client(token=None):
    return TestClient(main.app, headers={"X-Petition-Session": token or secrets.token_urlsafe(32)})


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    path = tmp_path / "petitions.db"
    monkeypatch.setattr(config, "PETITION_DB", str(path))
    return path


@pytest.fixture
def alice():
    return session_client()


@pytest.fixture
def bob():
    return session_client()


def case(name, phone="9876543210"):
    return {"setup": {"docType": "auto", "spoken": "auto", "docLang": "auto"},
            "cur": {"lang": "kn", "docType": "govt_application", "docLang": "kn"},
            "fields": {"full_name": {"value": name}, "phone": {"value": phone}},
            "story": f"My name is {name}", "docFields": {"full_name": name}}


def test_each_session_lists_only_its_own_petitions(alice, bob):
    a = alice.post("/api/petitions", json={"status": "draft", "data": case("Ravi Kumar")}).json()
    b = bob.post("/api/petitions", json={"status": "confirmed", "data": case("Asha Devi", "9000000001")}).json()
    la, lb = alice.get("/api/petitions").json(), bob.get("/api/petitions").json()
    assert [p["id"] for p in la] == [a["id"]] and [p["title"] for p in la] == ["Ravi Kumar"]
    assert [p["id"] for p in lb] == [b["id"]] and [p["title"] for p in lb] == ["Asha Devi"]
    assert "Asha" not in str(la) and "Ravi" not in str(lb)  # names, document types, statuses: nothing crosses


def test_a_new_session_sees_no_history(alice):
    alice.post("/api/petitions", json={"data": case("Ravi Kumar")})
    assert session_client().get("/api/petitions").json() == []


def test_another_session_cannot_open_the_petition(alice, bob):
    pid = alice.post("/api/petitions", json={"data": case("Ravi Kumar")}).json()["id"]
    r = bob.get(f"/api/petitions/{pid}")
    assert r.status_code == 404 and "Ravi" not in r.text and "9876543210" not in r.text
    # the same answer as for an id that never existed: nothing reveals that the petition is there
    missing = bob.get("/api/petitions/doesnotexist")
    assert missing.status_code == 404 and missing.json() == r.json()
    assert alice.get(f"/api/petitions/{pid}").json()["data"] == case("Ravi Kumar")


def test_another_session_cannot_delete_the_petition(alice, bob):
    pid = alice.post("/api/petitions", json={"data": case("Ravi Kumar")}).json()["id"]
    assert bob.delete(f"/api/petitions/{pid}").status_code == 404
    assert alice.get(f"/api/petitions/{pid}").status_code == 200  # still there
    assert alice.delete(f"/api/petitions/{pid}").status_code == 200


def test_another_session_cannot_overwrite_or_take_over_the_petition(alice, bob):
    """The autosave (and Resume draft) writes with PUT /api/petitions/{id}: a foreign id is refused, not taken over."""
    a = alice.post("/api/petitions", json={"status": "draft", "data": case("Ravi Kumar")}).json()
    r = bob.put(f"/api/petitions/{a['id']}", json={"status": "approved", "data": case("Mallory")})
    assert r.status_code == 404
    got = alice.get(f"/api/petitions/{a['id']}").json()
    assert got["data"] == case("Ravi Kumar") and got["status"] == "draft" and got["updated_at"] == a["updated_at"]
    assert bob.get("/api/petitions").json() == []  # and Bob did not get a copy under that id either


def test_resuming_someone_elses_draft_id_reveals_nothing(alice, bob):
    """A local draft carries its petition id. Used from another session, that id gives neither the data nor access."""
    pid = alice.put("/api/petitions/draft0001", json={"status": "draft", "data": case("Ravi Kumar")}).json()["id"]
    assert bob.get(f"/api/petitions/{pid}").status_code == 404
    assert bob.put(f"/api/petitions/{pid}", json={"status": "draft", "data": case("Bob")}).status_code == 404
    assert alice.get(f"/api/petitions/{pid}").json()["data"]["fields"]["full_name"]["value"] == "Ravi Kumar"


def test_same_session_on_a_new_client_keeps_its_history():
    token = secrets.token_urlsafe(32)
    pid = session_client(token).post("/api/petitions", json={"data": case("Ravi Kumar")}).json()["id"]
    assert [p["id"] for p in session_client(token).get("/api/petitions").json()] == [pid]


@pytest.mark.parametrize("headers", [{}, {"X-Petition-Session": ""}, {"X-Petition-Session": "device-1234"},
                                     {"X-Petition-Session": "a" * 42}, {"X-Petition-Session": "a" * 43 + "!"}],
                         ids=["none", "empty", "device-id", "too-short", "bad-chars"])
def test_every_petition_endpoint_requires_a_real_session(alice, headers):
    pid = alice.post("/api/petitions", json={"data": case("Ravi Kumar")}).json()["id"]
    anon = TestClient(main.app, headers=headers)
    calls = [anon.get("/api/petitions"), anon.post("/api/petitions", json={"data": case("X")}),
             anon.get(f"/api/petitions/{pid}"), anon.put(f"/api/petitions/{pid}", json={"data": case("X")}),
             anon.delete(f"/api/petitions/{pid}")]
    for r in calls:
        assert r.status_code == 401 and r.json()["detail"]["code"] == "NO_SESSION", r.request.method
        assert "Ravi" not in r.text
    assert alice.get(f"/api/petitions/{pid}").json()["data"] == case("Ravi Kumar")


def test_the_secret_itself_is_never_stored(db):
    token = secrets.token_urlsafe(32)
    session_client(token).post("/api/petitions", json={"data": case("Ravi Kumar")})
    with sqlite3.connect(db) as con:
        owners = [r[0] for r in con.execute("SELECT owner FROM petitions")]
    assert owners == [hashlib.sha256(token.encode()).hexdigest()]
    assert token not in db.read_bytes().decode("latin-1")


def test_petitions_saved_before_sessions_are_deleted(db, alice):
    with sqlite3.connect(db) as con:  # the old table: no owner column
        con.executescript("""CREATE TABLE petitions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, status TEXT NOT NULL, doc_type TEXT, language TEXT, doc_language TEXT,
            title TEXT NOT NULL DEFAULT '', data TEXT NOT NULL);
            INSERT INTO petitions VALUES ('old1', '2026-01-01', '2026-01-01', 'draft', 'govt_application', 'kn',
            'kn', 'Old Name', '{"fields": {}}');""")
    assert alice.get("/api/petitions").json() == []  # first use upgrades the table and removes ownerless rows
    assert alice.get("/api/petitions/old1").status_code == 404
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM petitions").fetchone()[0] == 0
    # the id is free again: reusing it creates a new petition for the caller, nothing of the old one comes back
    r = alice.put("/api/petitions/old1", json={"data": case("Ravi Kumar")}).json()
    assert r["title"] == "Ravi Kumar" and r["created_at"] != "2026-01-01"


def test_cleanup_keeps_every_owned_petition(db, alice, bob):
    a = alice.post("/api/petitions", json={"data": case("Ravi Kumar")}).json()["id"]
    b = bob.post("/api/petitions", json={"data": case("Asha Devi")}).json()["id"]
    from app import store
    store._ready.clear()  # a server restart: the cleanup runs again on the next open
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO petitions (id, created_at, updated_at, status, title, data) "
                    "VALUES ('legacy', 'x', 'x', 'draft', 'Old', '{}')")
    assert [p["id"] for p in alice.get("/api/petitions").json()] == [a]
    assert [p["id"] for p in bob.get("/api/petitions").json()] == [b]
    with sqlite3.connect(db) as con:
        assert sorted(r[0] for r in con.execute("SELECT id FROM petitions")) == sorted([a, b])


def test_petition_responses_are_never_cached(alice):
    pid = alice.post("/api/petitions", json={"data": case("Ravi Kumar")}).json()["id"]
    for r in (alice.get("/api/petitions"), alice.get(f"/api/petitions/{pid}")):
        assert r.headers["cache-control"] == "no-store"
        assert "x-petition-session" in r.headers.get("vary", "").lower()
