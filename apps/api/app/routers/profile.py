from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db
from app.core.queue import enqueue_compute_matches_for_user
from app.core.storage import save_resume_file
from app.models.preference import Preference
from app.models.profile import Profile
from app.models.skill import Skill
from app.models.user import User
from app.models.user_skill import UserSkill
from app.schemas.profile import (
    PreferenceIn,
    PreferenceOut,
    ProfileIn,
    ProfileOut,
    ProfileSkillOut,
    ProfileStrengthOut,
    ResumeDraftOut,
    ResumeFieldOut,
)
from app.services import profile_service
from app.services.resume_parser import UnsupportedFileTypeError, parse_resume

router = APIRouter(prefix="/profile", tags=["profile"])

MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = (".pdf", ".docx")


@router.post("/resume", response_model=ResumeDraftOut)
async def upload_resume(
    file: UploadFile,
    user: User = Depends(get_current_user),
) -> ResumeDraftOut:
    if not file.filename or not file.filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only PDF or DOCX files are accepted.")

    content = await file.read()
    if len(content) > MAX_RESUME_SIZE_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Resume must be 5 MB or smaller.")

    try:
        draft = parse_resume(file.filename, content)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    resume_ref = save_resume_file(file.filename, content)

    # AC2: every extracted field is returned for confirmation/edit — nothing
    # is saved to the profile until the user confirms via PUT /profile.
    return ResumeDraftOut(
        full_name=ResumeFieldOut(value=draft.full_name.value, confidence=draft.full_name.confidence),
        email=ResumeFieldOut(value=draft.email.value, confidence=draft.email.confidence),
        phone=ResumeFieldOut(value=draft.phone.value, confidence=draft.phone.confidence),
        education=ResumeFieldOut(value=draft.education.value, confidence=draft.education.confidence),
        experience=ResumeFieldOut(
            value=draft.experience.value, confidence=draft.experience.confidence
        ),
        projects=ResumeFieldOut(value=draft.projects.value, confidence=draft.projects.confidence),
        certifications=ResumeFieldOut(
            value=draft.certifications.value, confidence=draft.certifications.confidence
        ),
        languages=ResumeFieldOut(value=draft.languages.value, confidence=draft.languages.confidence),
        skills=ResumeFieldOut(value=draft.skills.value, confidence=draft.skills.confidence),
        resume_ref=resume_ref,
    )


async def _profile_response(db: AsyncSession, profile: Profile) -> ProfileOut:
    rows = await db.execute(
        select(Skill.canonical_name, UserSkill.proficiency, UserSkill.evidence_type)
        .join(UserSkill, UserSkill.skill_id == Skill.id)
        .where(UserSkill.user_id == profile.user_id)
        .order_by(Skill.canonical_name)
    )
    response = ProfileOut.model_validate(profile)
    response.skills = [
        ProfileSkillOut(name=name, proficiency=proficiency, evidence_type=evidence)
        for name, proficiency, evidence in rows
    ]
    return response


@router.get("", response_model=ProfileOut)
async def get_profile(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> ProfileOut:
    profile = await profile_service.get_or_create_profile(db, user.id)
    await db.commit()
    return await _profile_response(db, profile)


@router.put("", response_model=ProfileOut)
async def put_profile(
    payload: ProfileIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProfileOut:
    """Persists a confirmed profile — the single write path for both the
    post-resume-parse confirmation flow and the guided-manual-entry
    fallback (US-3.1 AC2/AC4).
    """
    profile = await profile_service.save_confirmed_profile(db, user.id, payload)
    enqueue_compute_matches_for_user(str(user.id))
    return await _profile_response(db, profile)


@router.get("/strength", response_model=ProfileStrengthOut)
async def get_profile_strength(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> ProfileStrengthOut:
    profile = await profile_service.get_or_create_profile(db, user.id)

    pref_result = await db.execute(select(Preference).where(Preference.user_id == user.id))
    has_preferences = pref_result.scalar_one_or_none() is not None

    skill_result = await db.execute(select(UserSkill).where(UserSkill.user_id == user.id))
    skill_count = len(skill_result.scalars().all())

    await db.commit()

    return ProfileStrengthOut(
        profile_strength=profile.profile_strength,
        top_actions=profile_service.suggest_top_actions(profile, has_preferences, skill_count),
    )


@router.put("/preferences", response_model=PreferenceOut)
async def put_preferences(
    payload: PreferenceIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferenceOut:
    result = await db.execute(select(Preference).where(Preference.user_id == user.id))
    preference = result.scalar_one_or_none()

    if preference is None:
        preference = Preference(user_id=user.id, **payload.model_dump())
        db.add(preference)
    else:
        for key, value in payload.model_dump().items():
            setattr(preference, key, value)

    await db.commit()
    await db.refresh(preference)
    enqueue_compute_matches_for_user(str(user.id))
    return PreferenceOut.model_validate(preference)
