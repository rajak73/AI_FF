import pytest
from httpx import ASGITransport, AsyncClient

from app.core.deps import get_db, get_redis, get_settings
from app.core.security import create_access_token
from app.main import app
from app.models.skill import Skill, SkillStatus
from app.models.source import Source, SourceStatus, SourceType
from app.models.user import User


async def _make_client(db_session, redis_client, settings, is_admin: bool):
    user = User(phone_number="+919812399999", phone_verified=True, is_admin=is_admin)
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_redis] = lambda: redis_client
    app.dependency_overrides[get_settings] = lambda: settings

    token = create_access_token(str(user.id))
    transport = ASGITransport(app=app)
    return AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    )


@pytest.fixture
async def admin_client(db_session, redis_client, settings):
    client = await _make_client(db_session, redis_client, settings, is_admin=True)
    async with client as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def non_admin_client(db_session, redis_client, settings):
    client = await _make_client(db_session, redis_client, settings, is_admin=False)
    async with client as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_non_admin_is_forbidden(non_admin_client):
    resp = await non_admin_client.get("/api/v1/admin/sources")
    assert resp.status_code == 403


async def test_admin_lists_sources(admin_client, db_session):
    db_session.add(
        Source(
            name="greenhouse:acme",
            type=SourceType.greenhouse,
            config={"company_token": "acme"},
            status=SourceStatus.enabled,
        )
    )
    await db_session.commit()

    resp = await admin_client.get("/api/v1/admin/sources")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_admin_promotes_pending_skill(admin_client, db_session):
    skill = Skill(canonical_name="Rust", aliases=[], status=SkillStatus.pending_review)
    db_session.add(skill)
    await db_session.commit()
    await db_session.refresh(skill)

    resp = await admin_client.post(f"/api/v1/admin/skills/{skill.id}/promote")
    assert resp.status_code == 200
    assert resp.json()["canonical_name"] == "Rust"

    pending_resp = await admin_client.get("/api/v1/admin/skills/pending")
    assert pending_resp.json() == []
