from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.preference import Preference
from app.models.profile import Profile
from app.models.user_skill import EvidenceType, Proficiency, SkillSource, UserSkill
from app.schemas.profile import ProfileIn
from app.services.skill_service import match_or_create_skills

STRENGTH_WEIGHTS = {
    "full_name": 10,
    "education": 25,
    "experience": 15,
    "skills": 30,
    "projects": 10,
    "preferences": 10,
}


def compute_profile_strength(profile: Profile, has_preferences: bool, skill_count: int) -> int:
    score = 0
    if profile.full_name:
        score += STRENGTH_WEIGHTS["full_name"]
    if profile.education:
        score += STRENGTH_WEIGHTS["education"]
    if profile.experience:
        score += STRENGTH_WEIGHTS["experience"]
    if skill_count > 0:
        score += min(STRENGTH_WEIGHTS["skills"], skill_count * 5)
    if profile.projects:
        score += STRENGTH_WEIGHTS["projects"]
    if has_preferences:
        score += STRENGTH_WEIGHTS["preferences"]
    return min(score, 100)


def suggest_top_actions(profile: Profile, has_preferences: bool, skill_count: int) -> list[str]:
    """US-3.4: the top 3 actions that would most improve match quality,
    ranked by the same weights the strength score uses so the highest-value
    gap surfaces first.
    """
    gaps = []
    if skill_count == 0:
        gaps.append((STRENGTH_WEIGHTS["skills"], "Add your skills"))
    elif skill_count < 5:
        gaps.append((STRENGTH_WEIGHTS["skills"] - skill_count * 5, "Add a few more skills"))
    if not profile.education:
        gaps.append((STRENGTH_WEIGHTS["education"], "Add your education details"))
    if not profile.experience:
        gaps.append((STRENGTH_WEIGHTS["experience"], "Add work or internship experience"))
    if not profile.projects:
        gaps.append((STRENGTH_WEIGHTS["projects"], "Add a project"))
    if not has_preferences:
        gaps.append((STRENGTH_WEIGHTS["preferences"], "Set your job preferences"))
    if not profile.full_name:
        gaps.append((STRENGTH_WEIGHTS["full_name"], "Add your full name"))

    gaps.sort(key=lambda g: g[0], reverse=True)
    return [label for _weight, label in gaps[:3]]


async def get_or_create_profile(db: AsyncSession, user_id: uuid.UUID) -> Profile:
    result = await db.execute(select(Profile).where(Profile.user_id == user_id))
    profile = result.scalar_one_or_none()
    if profile is None:
        profile = Profile(user_id=user_id)
        db.add(profile)
        await db.flush()
    return profile


async def save_confirmed_profile(db: AsyncSession, user_id: uuid.UUID, payload: ProfileIn) -> Profile:
    """Persists a profile the user has reviewed and confirmed (US-3.1 AC2)
    — this is the single write path for both the post-resume-parse
    confirmation flow and the guided-manual-entry fallback (US-3.1 AC4),
    since both ultimately produce the same structured payload.
    """
    profile = await get_or_create_profile(db, user_id)

    profile.full_name = payload.full_name
    profile.dob_year = payload.dob_year
    profile.education = [e.model_dump() for e in payload.education]
    profile.experience = [e.model_dump() for e in payload.experience]
    profile.projects = payload.projects
    profile.certifications = payload.certifications
    profile.languages = payload.languages
    profile.total_experience_years = payload.total_experience_years
    if payload.resume_ref:
        profile.resume_ref = payload.resume_ref

    await db.execute(delete(UserSkill).where(UserSkill.user_id == user_id))
    skill_names = [s.name for s in payload.skills]
    matched_skills = await match_or_create_skills(db, skill_names)
    skills_by_name = {s.canonical_name.strip().lower(): s for s in matched_skills}

    for skill_in in payload.skills:
        skill = skills_by_name.get(skill_in.name.strip().lower())
        if skill is None:
            continue
        db.add(
            UserSkill(
                user_id=user_id,
                skill_id=skill.id,
                proficiency=Proficiency(skill_in.proficiency),
                evidence_type=EvidenceType(skill_in.evidence_type),
                source=SkillSource.manual,
            )
        )

    result = await db.execute(select(UserSkill).where(UserSkill.user_id == user_id))
    skill_count = len(result.scalars().all())

    pref_result = await db.execute(select(Preference).where(Preference.user_id == user_id))
    has_preferences = pref_result.scalar_one_or_none() is not None

    profile.profile_strength = compute_profile_strength(profile, has_preferences, skill_count)

    await db.commit()
    await db.refresh(profile)
    return profile
