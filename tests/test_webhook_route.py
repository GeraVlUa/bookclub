import logging

from tests.conftest import WEBHOOK_SECRET

HEADER = "X-Telegram-Bot-Api-Secret-Token"


def message_update(text: str, update_id: int = 1) -> dict:
    update = {
        "update_id": update_id,
        "message": {
            "message_id": 1,
            "date": 1_700_000_000,
            "chat": {"id": 42, "type": "private"},
            "from": {"id": 42, "is_bot": False, "first_name": "Ann"},
            "text": text,
        },
    }
    if text.startswith("/"):
        update["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text)}]
    return update


START = message_update("/start")


def test_webhook_rejects_a_missing_secret(client, bot_session):
    assert client.post("/tg/webhook", json=START).status_code == 403
    assert bot_session.calls == []


def test_webhook_rejects_a_wrong_empty_or_non_ascii_secret(client, bot_session):
    for bad in ("wrong", "", WEBHOOK_SECRET[:-1], "секрет-секрет-секрет".encode()):
        r = client.post("/tg/webhook", json=START, headers={HEADER: bad})
        assert r.status_code == 403, bad
    # A real /start that would be answered: nothing may reach the dispatcher.
    assert bot_session.calls == []


def test_webhook_accepts_the_configured_secret(client, bot_session):
    r = client.post("/tg/webhook", json=START, headers={HEADER: WEBHOOK_SECRET})
    assert r.status_code == 200
    assert len(bot_session.sent_messages) == 1


def test_webhook_acknowledges_an_update_that_fails_to_process(client, bot_session, caplog):
    # Telegram redelivers on a 5xx, so a poison update must be logged and acknowledged.
    with caplog.at_level(logging.ERROR, logger="server.bot.webhook"):
        r = client.post(
            "/tg/webhook", json={"not": "an update"}, headers={HEADER: WEBHOOK_SECRET}
        )
    assert r.status_code == 200
    assert any(rec.exc_info for rec in caplog.records)


def test_webhook_answers_5xx_when_a_handler_fails_so_telegram_redelivers(
    client, bot_session, caplog, monkeypatch
):
    # Handlers write to the database now: acknowledging a failed one would lose the update.
    from server.bot import bot as bot_module

    async def failing(bot, update):
        raise ConnectionError("database down")

    monkeypatch.setattr(bot_module.dispatcher, "feed_update", failing)
    with caplog.at_level(logging.ERROR, logger="server.bot.webhook"):
        r = client.post("/tg/webhook", json=START, headers={HEADER: WEBHOOK_SECRET})
    assert r.status_code == 500
    assert any(rec.exc_info for rec in caplog.records)
