"""Saved petitions: local SQLite store (/api/petitions)."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config, main

client = TestClient(main.app, headers={"X-Petition-Session": "s" * 43})  # one browser session


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    path = tmp_path / "sub" / "petitions.db"  # the folder is created on first use
    monkeypatch.setattr(config, "PETITION_DB", str(path))
    return path


def case(name="Ravi Kumar", lang="kn"):
    return {
        "setup": {"docType": "auto", "spoken": "auto", "docLang": "auto", "place": "Hebbal"},
        "cur": {"lang": lang, "docType": "govt_application", "docLang": lang},
        "fields": {"full_name": {"value": name, "status": "UNCONFIRMED"}, "phone": {"value": "9876543210"}},
        "story": "ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್",
    }


def test_create_get_update_list_delete(db):
    r = client.post("/api/petitions", json={"status": "draft", "data": case()})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["title"] == "Ravi Kumar" and p["status"] == "draft" and p["language"] == "kn"
    assert p["doc_type"] == "govt_application" and db.exists()

    got = client.get(f"/api/petitions/{p['id']}").json()
    assert got["data"] == case()  # stored exactly as sent, Kannada text included

    upd = client.put(f"/api/petitions/{p['id']}", json={"status": "approved", "data": case("Ravi K")}).json()
    assert upd["status"] == "approved" and upd["title"] == "Ravi K" and upd["created_at"] == p["created_at"]

    client.post("/api/petitions", json={"status": "draft", "data": case("Asha", "hi")})
    lst = client.get("/api/petitions").json()
    assert [x["title"] for x in lst][:2] in (["Asha", "Ravi K"], ["Ravi K", "Asha"]) and len(lst) == 2
    assert "data" not in lst[0]  # the list is a summary only

    assert client.delete(f"/api/petitions/{p['id']}").status_code == 200
    assert client.get(f"/api/petitions/{p['id']}").status_code == 404
    assert client.delete(f"/api/petitions/{p['id']}").status_code == 404
    assert len(client.get("/api/petitions").json()) == 1


def test_data_survives_a_restart(db):
    pid = client.post("/api/petitions", json={"data": case()}).json()["id"]
    # a new connection to the same file (what a container restart does) still has it
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT title FROM petitions WHERE id = ?", (pid,)).fetchone()[0] == "Ravi Kumar"


def test_put_with_unknown_id_creates_it():
    r = client.put("/api/petitions/abc123", json={"status": "draft", "data": case()})
    assert r.status_code == 200 and r.json()["id"] == "abc123"


def test_bad_input_is_rejected():
    assert client.post("/api/petitions", json={"status": "printed", "data": case()}).status_code == 422
    assert client.get("/api/petitions/../../etc").status_code in (404, 422)
    assert client.get("/api/petitions/a%20b").status_code == 422


def test_saving_switched_off_is_a_clear_503(monkeypatch):
    monkeypatch.setattr(config, "PETITION_DB", "")
    r = client.get("/api/petitions")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "STORE_DISABLED"
    assert client.get("/api/config").json()["history"] is False


def test_temporary_storage_is_said_not_hidden(monkeypatch):
    # a free host without a persistent disk: the app must not present the history as kept
    assert client.get("/api/config").json()["history_temporary"] is False  # default: unchanged wording
    monkeypatch.setattr(config, "HISTORY_TEMPORARY", True)
    j = client.get("/api/config").json()
    assert j["history"] is True and j["history_temporary"] is True
    monkeypatch.setattr(config, "PETITION_DB", "")  # saving off: no history, nothing to call temporary
    j = client.get("/api/config").json()
    assert j["history"] is False and j["history_temporary"] is False
