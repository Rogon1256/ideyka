import re
import string
from pydantic import BaseModel, ConfigDict, Field, field_validator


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
