import uuid

import pytest
from sqlalchemy import select

from app.models.profile import Profile
from app.models.user import User
from app.models.user_skill import UserSkill
from app.schemas.profile import EducationEntryIn, ProfileIn, SkillIn
from app.services import profile_service


@pytest.fixture
async def user_id(db_session):
    user = User(phone_number="+919812311111", phone_verified=True)
    db_session.add(user)
    await db_session.flush()
    return user.id


async def test_save_confirmed_profile_persists_fields_and_maps_skills(db_session, user_id):
    payload = ProfileIn(
        full_name="Ananya Sharma",
        dob_year=2002,
        education=[
            EducationEntryIn(degree="B.Tech", institution="ABC Institute", year=2024, cgpa=8.5)
        ],
        experience=[],
        projects=["Job matching app"],
        certifications=[],
        languages=["English"],
        skills=[SkillIn(name="Python", proficiency="intermediate", evidence_type="project")],
        resume_ref="resumes/abc.pdf",
    )

    profile = await profile_service.save_confirmed_profile(db_session, user_id, payload)

    assert profile.full_name == "Ananya Sharma"
    assert profile.education[0]["degree"] == "B.Tech"
    assert profile.resume_ref == "resumes/abc.pdf"
    assert profile.profile_strength > 0

    skills = (
        (await db_session.execute(select(UserSkill).where(UserSkill.user_id == user_id)))
        .scalars()
        .all()
    )
    assert len(skills) == 1


async def test_save_confirmed_profile_replaces_skills_on_resave(db_session, user_id):
    first = ProfileIn(skills=[SkillIn(name="Python")])
    await profile_service.save_confirmed_profile(db_session, user_id, first)

    second = ProfileIn(skills=[SkillIn(name="SQL"), SkillIn(name="React")])
    await profile_service.save_confirmed_profile(db_session, user_id, second)

    skills = (
        (await db_session.execute(select(UserSkill).where(UserSkill.user_id == user_id)))
        .scalars()
        .all()
    )
    assert len(skills) == 2  # old skill set is replaced, not appended to


async def test_suggest_top_actions_prioritises_biggest_gaps():
    # Direct unit test of the pure ranking function instead of round-tripping
    # through the DB — construct a bare profile-like object with the gaps
    # save_confirmed_profile would leave for a brand-new, empty profile.
    empty_profile = Profile(user_id=uuid.uuid4())
    actions = profile_service.suggest_top_actions(empty_profile, has_preferences=False, skill_count=0)

    assert len(actions) == 3
    assert "Add your skills" in actions
