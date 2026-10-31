from typing import Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    username: str
    displayName: str = Field(..., validation_alias=AliasChoices("displayName", "display_name"))
    role: str


class MeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    username: str
    displayName: str = Field(..., validation_alias=AliasChoices("displayName", "display_name"))
    role: str
    authenticated: bool = True
