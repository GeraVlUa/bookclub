from fastapi.testclient import TestClient

from server.bot.bot import get_bot
from server.main import app
from tests.fake_telegram import FakeSession, make_bot

# A plain text message nobody handles: a valid update that does nothing.
MINIMAL_UPDATE = {
    "update_id": 1,
    "message": {
        "message_id": 1,
        "date": 1_700_000_000,
        "chat": {"id": 42, "type": "private"},
        "from": {"id": 42, "is_bot": False, "first_name": "Ann"},
        "text": "hello",
    },
}
HEADER = "X-Telegram-Bot-Api-Secret-Token"


def test_webhook_rejects_a_missing_secret(client):
    assert client.post("/tg/webhook", json=MINIMAL_UPDATE).status_code == 403


def test_webhook_rejects_a_wrong_secret(client):
    r = client.post("/tg/webhook", json=MINIMAL_UPDATE, headers={HEADER: "wrong"})
    assert r.status_code == 403


def test_webhook_accepts_the_configured_secret(client):
    r = client.post("/tg/webhook", json=MINIMAL_UPDATE, headers={HEADER: "s"})
    assert r.status_code == 200


def test_webhook_feeds_the_update_to_the_dispatcher(env):
    session = FakeSession()
    app.dependency_overrides[get_bot] = lambda: make_bot(session)
    try:
        with TestClient(app) as c:
            r = c.post(
                "/tg/webhook",
                headers={HEADER: "s"},
                json={
                    "update_id": 2,
                    "message": {
                        "message_id": 1,
                        "date": 1_700_000_000,
                        "chat": {"id": 42, "type": "private"},
                        "from": {"id": 42, "is_bot": False, "first_name": "Ann"},
                        "text": "/start",
                        "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
                    },
                },
            )
        assert r.status_code == 200
        assert len(session.sent_messages) == 1
    finally:
        app.dependency_overrides.clear()
