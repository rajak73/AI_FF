import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import (
    admin,
    admin_abuse,
    alerts,
    auth,
    jobs,
    matches,
    profile,
    reverify,
    verification,
)

# INFO is where the dev-mode OTP log line (OTP_DEV_LOG_ONLY) is emitted —
# without this, uvicorn's default root log level (WARNING) swallows it and
# there is no way to complete signup locally without a real SMS provider.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")

settings = get_settings()

app = FastAPI(title="SkillMatch API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(profile.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(matches.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(admin_abuse.router, prefix="/api/v1")
app.include_router(alerts.router, prefix="/api/v1")
app.include_router(reverify.router, prefix="/api/v1")
app.include_router(verification.router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
