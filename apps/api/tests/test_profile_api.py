import io

import docx
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.deps import get_db, get_redis, get_settings
from app.core.security import create_access_token
from app.main import app
from app.models.user import User

PHONE = "+919812300000"


@pytest.fixture
async def authed_client(db_session, redis_client, settings):
    user = User(phone_number=PHONE, phone_verified=True)
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_redis] = lambda: redis_client
    app.dependency_overrides[get_settings] = lambda: settings

    token = create_access_token(str(user.id))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


async def test_put_and_get_profile(authed_client):
    resp = await authed_client.put(
        "/api/v1/profile",
        json={
            "full_name": "Ananya Sharma",
            "skills": [{"name": "Python", "proficiency": "intermediate"}],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["full_name"] == "Ananya Sharma"
    assert body["profile_strength"] > 0

    resp = await authed_client.get("/api/v1/profile")
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Ananya Sharma"


async def test_profile_strength_lists_top_actions(authed_client):
    resp = await authed_client.get("/api/v1/profile/strength")
    assert resp.status_code == 200
    body = resp.json()
    assert "top_actions" in body
    assert len(body["top_actions"]) <= 3


async def test_put_preferences(authed_client):
    resp = await authed_client.put(
        "/api/v1/profile/preferences",
        json={"role_families": ["engineering"], "locations": ["Bengaluru"], "remote_ok": True},
    )
    assert resp.status_code == 200
    assert resp.json()["role_families"] == ["engineering"]


async def test_resume_upload_returns_draft_without_persisting(authed_client):
    document = docx.Document()
    document.add_paragraph("Ananya Sharma")
    document.add_paragraph("ananya@example.com")
    document.add_paragraph("Skills")
    document.add_paragraph("Python, SQL")
    buffer = io.BytesIO()
    document.save(buffer)
    buffer.seek(0)

    resp = await authed_client.post(
        "/api/v1/profile/resume",
        files={
            "file": (
                "resume.docx",
                buffer,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"]["value"] == "ananya@example.com"
    assert "resume_ref" in body

    # AC2: nothing is saved until the user confirms via PUT /profile.
    profile_resp = await authed_client.get("/api/v1/profile")
    assert profile_resp.json()["full_name"] is None


async def test_resume_upload_rejects_wrong_extension(authed_client):
    resp = await authed_client.post(
        "/api/v1/profile/resume",
        files={"file": ("resume.txt", io.BytesIO(b"hello"), "text/plain")},
    )
    assert resp.status_code == 400


async def test_profile_requires_auth(db_session, redis_client, settings):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_redis] = lambda: redis_client
    app.dependency_overrides[get_settings] = lambda: settings

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/api/v1/profile")
        assert resp.status_code == 401

    app.dependency_overrides.clear()


async def test_profile_edit_preserves_saved_skills(authed_client):
    url = "/api/v1/profile"
    skills = [
        {"name": "Python", "proficiency": "intermediate", "evidence_type": "project"},
        {"name": "SQL", "proficiency": "beginner", "evidence_type": "none"},
    ]
    assert (await authed_client.get(url)).json()["skills"] == []

    saved = await authed_client.put(url, json={"skills": list(reversed(skills))})
    assert saved.status_code == 200
    assert saved.json()["skills"] == skills

    profile = (await authed_client.get(url)).json()
    assert profile["skills"] == skills
    profile["projects"] = ["Inventory dashboard"]
    edited = await authed_client.put(url, json=profile)
    assert edited.status_code == 200
    assert edited.json()["skills"] == skills

    reloaded = (await authed_client.get(url)).json()
    assert reloaded["projects"] == profile["projects"]
    assert reloaded["skills"] == skills
