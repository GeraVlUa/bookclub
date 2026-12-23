"""The development fake user is the project's one deliberate authorization bypass.

These tests are as much about the bypass staying shut as about it working.
"""

import pytest

from server.auth.dev_user import fake_user
from server.auth.init_data import TelegramUser
from server.config import Settings

DEV_USER = '{"id":1,"first_name":"Dev"}'


def settings_for(env, dev_fake_user) -> Settings:
    # model_construct skips validation on purpose: `env` is a Literal, and the point of some
    # tests is to hand the gate values the real Settings would refuse to carry.
    return Settings.model_construct(env=env, dev_fake_user=dev_fake_user)


def test_returns_a_user_only_in_development_with_the_variable_set():
    user = fake_user(settings_for("development", DEV_USER))
    assert isinstance(user, TelegramUser)
    assert user.id == 1
    assert user.first_name == "Dev"


def test_returns_none_in_development_without_the_variable():
    assert fake_user(settings_for("development", None)) is None


def test_returns_none_in_production_even_with_the_variable_set():
    assert fake_user(settings_for("production", DEV_USER)) is None


@pytest.mark.parametrize("env", ["production", "PRODUCTION", "prod", "Development", " development", "", None])
def test_anything_that_is_not_exactly_development_is_closed(env):
    assert fake_user(settings_for(env, DEV_USER)) is None


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not json",
        "123",
        "[]",
        "null",
        '{"id":1}',
        '{"first_name":"Dev"}',
        '{"id":"abc","first_name":"Dev"}',
        '{"id":-5,"first_name":"Dev"}',
        '{"id":0,"first_name":"Dev"}',
        '{"id":true,"first_name":"Dev"}',
    ],
)
def test_a_malformed_variable_is_a_refusal_not_a_crash_or_an_identity(raw):
    assert fake_user(settings_for("development", raw)) is None


def test_the_fake_user_carries_no_extra_identity_fields():
    user = fake_user(settings_for("development", DEV_USER))
    assert user.username is None and user.photo_url is None and user.language_code is None


def test_real_settings_from_the_environment_gate_both_ways(env):
    from server.config import get_settings

    assert fake_user(get_settings()) is None  # development, variable unset

    env.setenv("DEV_FAKE_USER", DEV_USER)
    get_settings.cache_clear()
    assert fake_user(get_settings()).id == 1

    env.setenv("ENV", "production")
    get_settings.cache_clear()
    assert fake_user(get_settings()) is None  # a leaked variable in production


def test_a_malformed_variable_is_refused_with_a_warning_that_omits_the_value(caplog):
    with caplog.at_level("WARNING", logger="server.auth.dev_user"):
        assert fake_user(settings_for("development", '{"id":1,"first_nam":"Typo"}')) is None
    assert "DEV_FAKE_USER" in caplog.text
    assert "Typo" not in caplog.text


def test_a_closed_gate_logs_nothing(caplog):
    with caplog.at_level("WARNING", logger="server.auth.dev_user"):
        assert fake_user(settings_for("production", "not json")) is None
    assert caplog.text == ""
