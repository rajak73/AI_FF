from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, field_validator

from app.models.identity import LivenessStatus, VerificationLevel


class LivenessStartOut(BaseModel):
    challenge_id: str
    prompts: list[str]
    expires_at: datetime


class LivenessCompleteOut(BaseModel):
    status: str  # "verified" | "failed" | "blocked" | "manual_review"
    retries_left: int | None
    message: str


class VerificationStatusOut(BaseModel):
    liveness_status: LivenessStatus
    verification_level: VerificationLevel
    institution_verified: bool
    attempts_used: int
    consent_given: bool


class InstitutionEmailIn(BaseModel):
    email: str

    # EmailStr needs the email-validator extra (not installed); a light shape
    # check is enough here — the real gate is the domain allowlist + the code
    # actually reaching the mailbox.
    @field_validator("email")
    @classmethod
    def _basic_email_shape(cls, value: str) -> str:
        value = value.strip()
        local, sep, domain = value.rpartition("@")
        if not sep or not local or "." not in domain:
            raise ValueError("must be a valid email address")
        return value


class InstitutionConfirmIn(InstitutionEmailIn):
    code: str


class InstitutionConfirmOut(BaseModel):
    institution_verified: bool
