from pydantic import BaseModel, Field


class ReverifyConfirmIn(BaseModel):
    otp: str = Field(..., min_length=4, max_length=8)
