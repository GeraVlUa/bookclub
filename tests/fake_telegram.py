"""A fake aiogram session: records outgoing API calls and never opens a socket."""

from datetime import datetime, timezone

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.methods import GetMe, SendMessage
from aiogram.types import Chat, Message, Update, User

BOT_USER = User(id=1, is_bot=True, first_name="Bookclub", username="bookclub_test_bot")


class FakeSession(BaseSession):
    def __init__(self, *, unauthorized: bool = False):
        super().__init__()
        self.unauthorized = unauthorized
        self.calls: list = []

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if self.unauthorized:
            raise TelegramUnauthorizedError(method=method, message="Unauthorized")
        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, SendMessage):
            return Message(
                message_id=len(self.calls),
                date=datetime.now(timezone.utc),
                chat=Chat(id=method.chat_id, type="private"),
                text=method.text,
            )
        return True

    async def stream_content(self, *args, **kwargs):  # pragma: no cover - unused
        raise NotImplementedError

    async def close(self):
        pass

    @property
    def sent_messages(self) -> list[SendMessage]:
        return [c for c in self.calls if isinstance(c, SendMessage)]


def make_bot(session: FakeSession | None = None) -> Bot:
    return Bot("123:abc", session=session or FakeSession())


def private_message_update(text: str, update_id: int = 1, chat_type: str = "private") -> Update:
    return Update.model_validate(
        {
            "update_id": update_id,
            "message": {
                "message_id": 10,
                "date": 1_700_000_000,
                "chat": {"id": 42, "type": chat_type, "first_name": "Ann"},
                "from": {"id": 42, "is_bot": False, "first_name": "Ann"},
                "text": text,
                "entities": [{"type": "bot_command", "offset": 0, "length": len(text)}]
                if text.startswith("/")
                else [],
            },
        }
    )
