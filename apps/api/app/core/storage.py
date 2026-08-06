from __future__ import annotations

import uuid
from pathlib import Path

# Local-filesystem storage for dev. Production swaps this for object storage
# with signed URLs (BRD §14) — callers only depend on save_file()/ref, so
# that swap doesn't touch anything upstream.
UPLOADS_ROOT = Path(__file__).resolve().parent.parent.parent / "uploads"
UPLOAD_DIR = UPLOADS_ROOT / "resumes"
SELFIE_UPLOAD_DIR = UPLOADS_ROOT / "selfies"


def save_resume_file(filename: str, content: bytes) -> str:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix
    ref = f"{uuid.uuid4()}{suffix}"
    (UPLOAD_DIR / ref).write_bytes(content)
    return f"resumes/{ref}"


def save_selfie_file(filename: str, content: bytes) -> str:
    SELFIE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix
    ref = f"{uuid.uuid4()}{suffix}"
    (SELFIE_UPLOAD_DIR / ref).write_bytes(content)
    return f"selfies/{ref}"


def delete_file_by_ref(ref: str) -> bool:
    """Delete a stored file by its ref (e.g. "selfies/<uuid>.jpg").

    Returns True if a file was deleted, False if it didn't exist. Refs that
    escape the uploads root are rejected (never deleted).
    """
    path = (UPLOADS_ROOT / ref).resolve()
    if UPLOADS_ROOT.resolve() not in path.parents:
        return False
    if not path.is_file():
        return False
    path.unlink()
    return True
