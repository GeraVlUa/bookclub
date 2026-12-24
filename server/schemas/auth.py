from pydantic import BaseModel, Field, field_validator

from server.auth.email import normalize_email


class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("first_name")
    @classmethod
    def _first_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("empty first name")
        return value

    @field_validator("last_name")
    @classmethod
    def _last_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)


class VerifyEmailIn(BaseModel):
    token: str | None = Field(default=None, max_length=512)
    email: str | None = Field(default=None, max_length=254)
    code: str | None = Field(default=None, max_length=16)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return normalize_email(value) if value is not None else None


class EmailOnlyIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)


class ResetPasswordIn(BaseModel):
    token: str | None = Field(default=None, max_length=512)
    email: str | None = Field(default=None, max_length=254)
    code: str | None = Field(default=None, max_length=16)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return normalize_email(value) if value is not None else None


class LinkTelegramIn(BaseModel):
    init_data: str = Field(max_length=4096)
    token: str = Field(min_length=1, max_length=512)


class AddEmailIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        if len(value.strip()) == 0:
            raise ValueError("empty password")
        return value


class LinkTelegramOut(BaseModel):
    link: str


class MessageOut(BaseModel):
    message: str
