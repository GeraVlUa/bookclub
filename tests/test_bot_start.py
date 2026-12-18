from server.bot.bot import dispatcher
from server.config import get_settings
from server.i18n import t
from tests.fake_telegram import FakeSession, make_bot, private_message_update


async def test_start_replies_with_a_web_app_button(env):
    session = FakeSession()
    bot = make_bot(session)

    await dispatcher.feed_update(bot, private_message_update("/start"))

    sent = session.sent_messages[-1]
    assert sent.chat_id == 42
    assert sent.text == t("en", "start-greeting")
    button = sent.reply_markup.inline_keyboard[0][0]
    assert button.web_app is not None  # private chat: web_app is allowed
    assert button.web_app.url == get_settings().public_url
    assert button.text == t("en", "start-open-app")


async def test_other_text_gets_no_reply(env):
    session = FakeSession()
    await dispatcher.feed_update(make_bot(session), private_message_update("hello"))
    assert session.sent_messages == []


async def test_start_in_a_group_gets_no_reply(env):
    # web_app buttons work only in a private chat, so the handler must not answer here.
    session = FakeSession()
    update = private_message_update("/start", chat_type="supergroup")
    await dispatcher.feed_update(make_bot(session), update)
    assert session.sent_messages == []
