from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

Username = Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")]
Password = Annotated[SecretStr, Field(min_length=8, max_length=128)]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Username = Field(description="Логин с учётом регистра", examples=["analyst"])
    password: Password = Field(description="Пароль длиной от 8 до 128 символов")


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    is_admin: bool


class TokenResponse(BaseModel):
    access_token: str = Field(description="JWT для заголовка Authorization")
    token_type: Literal["bearer"] = "bearer"
