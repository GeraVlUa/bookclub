"""A fake aiogram session: records outgoing API calls and never opens a socket."""

from datetime import datetime, timezone

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.methods import GetChatMember, GetMe, SendMessage
from aiogram.types import Chat, Message, Update, User
from pydantic import TypeAdapter

BOT_USER = User(id=1, is_bot=True, first_name="Bookclub", username="bookclub_test_bot")


_CAN = {
    "can_be_edited": False, "can_manage_chat": False, "can_delete_messages": False,
    "can_manage_video_chats": False, "can_restrict_members": False,
    "can_promote_members": False, "can_change_info": False, "can_invite_users": False,
    "can_post_stories": False, "can_edit_stories": False, "can_delete_stories": False,
    "can_send_welcome_messages": False,
}  # fmt: skip
_RESTRICTED = {
    k: False
    for k in (
        "can_send_messages can_send_audios can_send_documents can_send_photos can_send_videos "
        "can_send_video_notes can_send_voice_notes can_send_polls can_send_other_messages "
        "can_add_web_page_previews can_react_to_messages can_edit_tag can_change_info "
        "can_invite_users can_pin_messages can_manage_topics"
    ).split()
}
_CHAT_MEMBER = TypeAdapter(GetChatMember.__returning__)


def chat_member_payload(status: str, user_id: int, *, is_member: bool = True) -> dict:
    """A getChatMember result of the given status, shaped the way Telegram sends it."""
    user = {"id": user_id, "is_bot": False, "first_name": "Ann"}
    base = {"status": status, "user": user}
    if status == "creator":
        return {**base, "is_anonymous": False}
    if status == "administrator":
        return {**base, **_CAN, "is_anonymous": False}
    if status == "restricted":
        return {**base, **_RESTRICTED, "is_member": is_member, "until_date": 0}
    if status == "kicked":
        return {**base, "until_date": 0}
    return base  # member, left


class FakeSession(BaseSession):
    def __init__(self, *, unauthorized: bool = False):
        super().__init__()
        self.unauthorized = unauthorized
        self.calls: list = []
        # getChatMember: a default answer, per-(chat, user) overrides, and an optional failure.
        self._default_status = "member"
        self._default_is_member = True
        self._chat_members: dict[tuple[int, int], tuple[str, bool]] = {}
        self.chat_member_error: Exception | None = None
        # sendMessage: an optional failure, to play a refusal or an outage.
        self.send_message_error: Exception | None = None

    def chat_member(
        self, status: str, *, chat_id: int | None = None, user_id: int | None = None,
        is_member: bool = True,
    ) -> None:
        """What getChatMember answers: for everyone, or only for one chat and user."""
        if chat_id is None and user_id is None:
            self._default_status, self._default_is_member = status, is_member
        else:
            self._chat_members[(chat_id, user_id)] = (status, is_member)

    @property
    def get_chat_member_calls(self) -> int:
        return sum(isinstance(c, GetChatMember) for c in self.calls)

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if self.unauthorized:
            raise TelegramUnauthorizedError(method=method, message="Unauthorized")
        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, GetChatMember):
            if self.chat_member_error is not None:
                raise self.chat_member_error
            status, is_member = self._chat_members.get(
                (method.chat_id, method.user_id), (self._default_status, self._default_is_member)
            )
            return _CHAT_MEMBER.validate_python(
                chat_member_payload(status, method.user_id, is_member=is_member)
            )
        if isinstance(method, SendMessage):
            if self.send_message_error is not None:
                raise self.send_message_error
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


def bot_added_to_group(
    chat_id: int,
    by_user: int = 7,
    *,
    title: str = "Gossip Club",
    language_code: str | None = None,
    old: str = "left",
    new: str = "member",
    chat_type: str = "supergroup",
    update_id: int = 1,
    adder_override: dict | None = None,
) -> Update:
    """A my_chat_member update: the bot's own status in a chat changed, done by `by_user`."""
    adder = {"id": by_user, "is_bot": False, "first_name": "Ann"}
    if language_code:
        adder["language_code"] = language_code
    if adder_override is not None:
        adder = adder_override
    bot = {"id": BOT_USER.id, "is_bot": True, "first_name": "Bookclub"}
    chat = {"id": chat_id, "type": chat_type}
    if chat_type != "private":
        chat["title"] = title
    return Update.model_validate(
        {
            "update_id": update_id,
            "my_chat_member": {
                "chat": chat,
                "from": adder,
                "date": 1_700_000_000,
                "old_chat_member": chat_member_payload(old, bot["id"]) | {"user": bot},
                "new_chat_member": chat_member_payload(new, bot["id"]) | {"user": bot},
            },
        }
    )


def button_pressed(
    data: str,
    *,
    chat_id: int,
    by_user: int,
    update_id: int = 1,
    language_code: str | None = None,
    inaccessible: bool = False,
) -> Update:
    """A callback_query update: `by_user` pressed an inline button on a bot message in a group."""
    presser = {"id": by_user, "is_bot": False, "first_name": "Ann"}
    if language_code:
        presser["language_code"] = language_code
    return Update.model_validate(
        {
            "update_id": update_id,
            "callback_query": {
                "id": "cb-1",
                "from": presser,
                "chat_instance": "ci",
                "data": data,
                "message": (
                    # Telegram marks a message the bot can no longer reach with date 0.
                    {
                        "message_id": 5,
                        "date": 0,
                        "chat": {"id": chat_id, "type": "supergroup", "title": "Gossip Club"},
                    }
                    if inaccessible
                    else {
                        "message_id": 5,
                        "date": 1_700_000_000,
                        "chat": {"id": chat_id, "type": "supergroup", "title": "Gossip Club"},
                        "from": {"id": BOT_USER.id, "is_bot": True, "first_name": "Bookclub"},
                        "text": "setup",
                    }
                ),
            },
        }
    )
