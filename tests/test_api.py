from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_main_screen_and_status_without_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert "Bol Pay" in client.get("/").text
    st = client.get("/api/status").json()
    assert st["ai_key_set"] is False and "key not set" in st["ai"]


def test_turn_roundtrip_and_bad_event():
    r = client.post("/api/turn", json={"event": {"type": "start"}}).json()
    sid = r["session"]
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "utterance", "text": "pay raju 90"}}).json()
    assert r["state"] == "confirm" and r["history"]
    assert client.post("/api/turn", json={"event": {"type": "hack"}}).status_code == 400
