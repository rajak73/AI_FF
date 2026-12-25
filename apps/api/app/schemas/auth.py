import uuid

from pydantic import BaseModel, ConfigDict, Field


class OTPRequestIn(BaseModel):
    phone_number: str = Field(..., pattern=r"^\+91[6-9]\d{9}$")


class OTPVerifyIn(BaseModel):
    phone_number: str = Field(..., pattern=r"^\+91[6-9]\d{9}$")
    otp: str = Field(..., min_length=4, max_length=8)
    password: str | None = Field(None, min_length=8)


class GoogleAuthIn(BaseModel):
    id_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    phone_number: str | None
    email: str | None
    phone_verified: bool
    email_verified: bool
    is_admin: bool
