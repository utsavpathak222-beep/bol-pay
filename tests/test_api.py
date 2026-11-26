import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def new_sid() -> str:
    return uuid.uuid4().hex


def ready_session(pin: str = "1111") -> str:
    sid = new_sid()
    client.post("/api/turn", json={"session": sid, "event": {"type": "start"}})
    client.post("/api/setup", json={"session": sid, "pin": pin, "confirm": pin})
    return sid


def test_main_screen_and_status_without_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert "Bol Pay" in client.get("/").text
    st = client.get("/api/status").json()
    assert st["ai_key_set"] is False and "key not set" in st["ai"]
    assert st["stt_key_set"] is False and "key not set" in st["stt"]


def test_setup_then_pay_end_to_end():
    sid = new_sid()
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "start"}}).json()
    assert r["state"] == "setup" and r["card"]["type"] == "setup"
    r = client.post("/api/setup", json={"session": sid, "pin": "4321", "confirm": "4312"}).json()
    assert r["state"] == "setup" and "did not match" in r["reply"]
    r = client.post("/api/setup", json={"session": sid, "pin": "4321", "confirm": "4321"}).json()
    assert r["state"] == "ready" and "25000" in r["reply"]
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "utterance", "text": "pay raju 90"}}).json()
    assert r["state"] == "confirm" and r["history"] and "Raju Auto" in r["hints"]
    client.post("/api/turn", json={"session": sid, "event": {"type": "yes"}})
    r = client.post("/api/pin", json={"session": sid, "pin": "0000"}).json()
    assert r["state"] == "await_pin" and "2 tries left" in r["reply"]
    r = client.post("/api/pin", json={"session": sid, "pin": "4321"}).json()
    assert r["card"]["type"] == "done" and "24910" in r["reply"]
    assert client.post("/api/turn", json={"event": {"type": "hack"}}).status_code == 400


def test_pin_is_ignored_in_conversation_events():
    sid = ready_session()
    client.post("/api/turn", json={"session": sid, "event": {"type": "utterance", "text": "pay raju 90"}})
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "yes", "pin": "1111"}}).json()
    assert r["state"] == "await_pin"      # the PIN in the event was dropped, nothing was paid


def test_listen_without_key_tells_browser_to_fall_back(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    r = client.post("/api/listen?session=" + new_sid(), content=b"RIFF....").json()
    assert r["fallback"] is True and r["why"] == "key not set"


def test_listen_with_sarvam_runs_a_turn(monkeypatch):
    from app import stt
    monkeypatch.setenv("SARVAM_API_KEY", "test")
    seen = {}

    def fake(audio, terms, timeout=8.0):
        seen["terms"] = terms
        return {"text": "Gupta Dairy ko saath rupaye bhejo", "lang": "hi"}

    monkeypatch.setattr(stt, "transcribe", fake)
    sid = ready_session()
    r = client.post(f"/api/listen?session={sid}", content=b"RIFF....").json()
    assert r["heard"].startswith("Gupta Dairy") and r["state"] == "confirm" and "60" in r["reply"]
    assert "Gupta Dairy" in seen["terms"] and "दूधवाला" in seen["terms"]


def test_listen_service_failure_falls_back(monkeypatch):
    from app import stt
    monkeypatch.setenv("SARVAM_API_KEY", "test")
    monkeypatch.setattr(stt, "transcribe", lambda audio, terms, timeout=8.0: None)
    r = client.post("/api/listen?session=" + ready_session(), content=b"RIFF....").json()
    assert r["fallback"] is True and r["why"] == "speech service failed"


def test_reset_forgets_account():
    sid = ready_session()
    r = client.post("/api/reset", json={"session": sid}).json()
    assert r["state"] == "setup"


def test_page_load_on_a_new_device_shows_pin_setup():
    """The page sends a settings event on load; a device with no demo account gets the set-up card."""
    sid = new_sid()
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "settings", "network": "ok"}}).json()
    assert r["state"] == "setup" and r["card"]["type"] == "setup"
    sid = ready_session()
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "settings", "network": "ok"}}).json()
    assert r["state"] == "ready"
