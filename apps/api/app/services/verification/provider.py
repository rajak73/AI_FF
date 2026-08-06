from __future__ import annotations

import hashlib
import math
import random
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

from app.core.config import Settings

# Prompt pool per design §1: the client guides the user through a random
# subset, in random order, so pre-recorded uploads can't match the sequence.
PROMPT_POOL = ("blink", "turn_left", "turn_right", "smile")
PROMPTS_PER_CHALLENGE = 3
CHALLENGE_TTL_SECONDS = 300

# Dev/QA markers (design §1): an image whose bytes contain FACE:<token> maps
# the token to a deterministic unit vector; LIVENESS:FAIL fails the check.
_FACE_MARKER_RE = re.compile(rb"FACE:([A-Za-z0-9_.-]+)")
_LIVENESS_FAIL_MARKER = b"LIVENESS:FAIL"


@dataclass
class LivenessChallenge:
    challenge_id: str
    prompts: list[str]
    expires_at: datetime


@dataclass
class LivenessResult:
    passed: bool
    reason: str | None = None


class FaceProvider(Protocol):
    """Vendor abstraction so a real face-recognition SDK can replace the dev
    implementation without touching the verification flow (design §1)."""

    def start_liveness_challenge(self) -> LivenessChallenge: ...

    def verify_liveness(self, challenge_id: str, frames: list[bytes]) -> LivenessResult: ...

    def extract_embedding(self, image: bytes) -> list[float]: ...


@dataclass
class DevFaceProvider:
    """Deterministic provider (FACE_PROVIDER=dev).

    Embeddings derive from a SHA-256 of the FACE:<token> marker found in the
    image bytes (whole-image hash when absent): same token => identical unit
    vector (cosine distance 0), different tokens => near-orthogonal. This
    makes the QA exit criterion — same face on two accounts gets blocked —
    testable end-to-end without a vendor SDK.
    """

    dim: int = 128
    _rng: random.Random = field(default_factory=random.Random, repr=False)

    def start_liveness_challenge(self) -> LivenessChallenge:
        prompts = self._rng.sample(PROMPT_POOL, PROMPTS_PER_CHALLENGE)
        return LivenessChallenge(
            challenge_id=uuid.uuid4().hex,
            prompts=prompts,
            expires_at=datetime.now(UTC) + timedelta(seconds=CHALLENGE_TTL_SECONDS),
        )

    def verify_liveness(self, challenge_id: str, frames: list[bytes]) -> LivenessResult:
        if any(_LIVENESS_FAIL_MARKER in frame for frame in frames):
            return LivenessResult(passed=False, reason="liveness_check_failed")
        return LivenessResult(passed=True)

    def extract_embedding(self, image: bytes) -> list[float]:
        marker = _FACE_MARKER_RE.search(image)
        seed = marker.group(1) if marker else hashlib.sha256(image).digest()

        # Expand the seed into `dim` floats in [-1, 1] via chained SHA-256,
        # then L2-normalise: deterministic, and independent tokens land
        # near-orthogonal in 128-d as random unit vectors do.
        values: list[float] = []
        for i in range(self.dim):
            digest = hashlib.sha256(seed + b"|" + str(i).encode()).digest()
            n = int.from_bytes(digest[:8], "big")
            values.append((n / float(2**64 - 1)) * 2.0 - 1.0)

        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]


def get_face_provider(settings: Settings) -> FaceProvider:
    if settings.face_provider == "dev":
        return DevFaceProvider(dim=settings.face_embedding_dim)
    raise ValueError(f"Unknown FACE_PROVIDER: {settings.face_provider!r}")
