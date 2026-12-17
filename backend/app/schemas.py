import re
import string
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterIn(StrictModel):
    login: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=8, max_length=128, repr=False)

    @field_validator("password")
    @classmethod
    def strong_password(cls, value):
        if not (re.search(r"[A-Z]", value) and re.search(r"[a-z]", value)
                and re.search(r"[0-9]", value) and any(char in string.punctuation for char in value)):
            raise ValueError("Пароль: заглавная и строчная латинские буквы, цифра и специальный символ.")
        return value


class LoginIn(StrictModel):
    login: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128, repr=False)


class IdeaIn(StrictModel):
    text: str = Field(min_length=1, max_length=5000)
    worked: StrictBool = False

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Идейка не может быть пустой.")
        return value


class IdeaPatch(StrictModel):
    text: str | None = Field(default=None, min_length=1, max_length=5000)
    worked: StrictBool | None = None

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("Идейка не может быть пустой.")
        return value

    @model_validator(mode="after")
    def supplied(self):
        if not self.model_fields_set or any(getattr(self, f) is None for f in self.model_fields_set):
            raise ValueError("Передайте text и/или worked, без null.")
        return self


class GrantIn(StrictModel):
    login: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    can_read: StrictBool = False
    can_update: StrictBool = False
    can_delete: StrictBool = False
