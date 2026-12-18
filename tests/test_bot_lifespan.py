import logging
import time

from fastapi.testclient import TestClient

from server.bot.bot import dispatcher, run_polling
from server.main import app
from tests.fake_telegram import FakeSession, make_bot


async def test_polling_with_a_bad_token_logs_once_and_returns(caplog):
    session = FakeSession(unauthorized=True)
    with caplog.at_level(logging.INFO, logger="server.bot"):
        await run_polling(make_bot(session), dispatcher)

    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1
    assert "BOT_TOKEN" in errors[0].getMessage()
    assert "not running" in errors[0].getMessage()
    assert len(session.calls) == 1  # one attempt, no retry loop


def test_app_serves_health_when_the_bot_is_not_running(env):
    env.setenv("RUN_BOT", "true")
    from server.bot import bot as bot_module

    session = FakeSession(unauthorized=True)
    env.setattr(bot_module, "get_bot", lambda: make_bot(session))
    with TestClient(app) as c:
        deadline = time.monotonic() + 5
        while not session.calls and time.monotonic() < deadline:
            time.sleep(0.01)  # wait for the background task's one attempt
        assert c.get("/health").status_code == 200
    assert len(session.calls) == 1
