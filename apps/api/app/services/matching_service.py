from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job, JobStatus
from app.models.job_eligibility import JobEligibility
from app.models.job_skill import JobSkill, RequirementType
from app.models.match import MODEL_VERSION, Match, MatchBucket
from app.models.preference import Preference
from app.models.profile import Profile
from app.models.skill import Skill
from app.models.user_skill import UserSkill

# Redistributed per the P2 no-embeddings decision: the BRD's 15%
# semantic-similarity component is dropped (no embedding model in this
# project) and folded into required-skill coverage (45% -> 60%).
REQUIRED_SKILL_WEIGHT = 0.60
PREFERRED_SKILL_WEIGHT = 0.15
EXPERIENCE_WEIGHT = 0.10
ELIGIBILITY_WEIGHT = 0.10
PREFERENCE_WEIGHT = 0.05

MIN_REQUIRED_SKILLS_FOR_SIGNAL = 3

STRONG_THRESHOLD = 75
GOOD_THRESHOLD = 55
STRETCH_THRESHOLD = 35


@dataclass
class SkillRequirement:
    skill_id: uuid.UUID
    name: str
    weight: float = 1.0


@dataclass
class EligibilityRule:
    rule_type: str
    rule_value: str
    is_hard: bool


@dataclass
class ProfileSnapshot:
    skill_ids: set[uuid.UUID]
    skill_names_by_id: dict[uuid.UUID, str]
    total_experience_years: int | None
    has_education: bool
    locations: list[str] = field(default_factory=list)
    remote_ok: bool = True
    job_types: list[str] = field(default_factory=list)
    min_compensation: int | None = None
    max_compensation: int | None = None
    has_preferences_set: bool = False


@dataclass
class JobSnapshot:
    required_skills: list[SkillRequirement]
    preferred_skills: list[SkillRequirement]
    experience_min: int | None
    experience_max: int | None
    eligibility_rules: list[EligibilityRule]
    location: list[str]
    remote_type: str
    job_type: str
    compensation_min: int | None
    compensation_max: int | None


@dataclass
class MatchResult:
    score: float
    bucket: MatchBucket
    breakdown: dict


def _skill_coverage(
    profile: ProfileSnapshot, job: JobSnapshot
) -> tuple[float, dict]:
    required_ids = {s.skill_id for s in job.required_skills}
    preferred_ids = {s.skill_id for s in job.preferred_skills}

    required_matched = required_ids & profile.skill_ids
    preferred_matched = preferred_ids & profile.skill_ids

    # A job with fewer than 3 identified required skills carries too little
    # signal to trust on its own (our extraction is taxonomy-mention-based,
    # not LLM-structured — see BRD US-4.2 AC3 on requirement_confidence).
    # Rather than the BRD's original "shift toward semantic similarity"
    # (which doesn't exist in this build), that weight folds into preferred
    # coverage — the only skill signal we actually have in that case.
    if len(required_ids) >= MIN_REQUIRED_SKILLS_FOR_SIGNAL:
        required_weight, preferred_weight = REQUIRED_SKILL_WEIGHT, PREFERRED_SKILL_WEIGHT
    else:
        required_weight, preferred_weight = 0.0, REQUIRED_SKILL_WEIGHT + PREFERRED_SKILL_WEIGHT

    required_coverage = len(required_matched) / len(required_ids) if required_ids else None
    preferred_coverage = len(preferred_matched) / len(preferred_ids) if preferred_ids else None

    contribution = (required_coverage or 0.0) * required_weight + (
        preferred_coverage or 0.0
    ) * preferred_weight

    missing = sorted(
        (s for s in (job.required_skills + job.preferred_skills) if s.skill_id not in profile.skill_ids),
        key=lambda s: s.weight,
        reverse=True,
    )
    matched_names = sorted(
        s.name for s in (job.required_skills + job.preferred_skills) if s.skill_id in profile.skill_ids
    )

    breakdown = {
        "required_skills_total": len(required_ids),
        "required_skills_matched": len(required_matched),
        "preferred_skills_total": len(preferred_ids),
        "preferred_skills_matched": len(preferred_matched),
        "matched_skills": matched_names,
        "missing_skills": [s.name for s in missing],
        "weight_shifted_to_preferred": required_weight == 0.0,
    }
    return contribution, breakdown


def _experience_fit(profile: ProfileSnapshot, job: JobSnapshot) -> tuple[float, dict]:
    years = profile.total_experience_years
    if years is None or (job.experience_min is None and job.experience_max is None):
        return 0.0, {"status": "unknown"}

    lower = job.experience_min or 0
    upper = job.experience_max

    if years < lower:
        gap = lower - years
        score = max(0.0, 1 - gap / max(lower, 1))
        return score, {"status": "below_minimum", "gap_years": gap}
    if upper is not None and years > upper:
        # Overqualified is a much softer signal than underqualified.
        return 0.8, {"status": "above_maximum"}
    return 1.0, {"status": "within_range"}


def _eligibility_check(profile: ProfileSnapshot, job: JobSnapshot) -> tuple[float, dict, bool]:
    if not job.eligibility_rules:
        return 1.0, {"passed": [], "failed_hard": []}, False

    passed, failed_hard = [], []
    for rule in job.eligibility_rules:
        if rule.rule_type == "degree":
            ok = profile.has_education
        elif rule.rule_type == "experience":
            try:
                required_years = int(rule.rule_value)
            except ValueError:
                ok = True
            else:
                ok = (profile.total_experience_years or 0) >= required_years
        else:
            ok = True  # not enough signal to fail an unknown rule type

        label = f"{rule.rule_type}: {rule.rule_value}"
        if ok:
            passed.append(label)
        elif rule.is_hard:
            failed_hard.append(label)
        else:
            passed.append(label)  # soft-fail rules don't count against the score

    score = len(passed) / len(job.eligibility_rules)
    has_hard_failure = len(failed_hard) > 0
    return score, {"passed": passed, "failed_hard": failed_hard}, has_hard_failure


def _preference_alignment(profile: ProfileSnapshot, job: JobSnapshot) -> tuple[float, dict]:
    if not profile.has_preferences_set:
        # No preferences set yet — don't penalise a brand-new profile for
        # something it was never asked to fill in.
        return 1.0, {"status": "no_preferences_set"}

    checks: list[bool] = []
    notes: dict = {}

    if profile.locations:
        location_match = bool(set(profile.locations) & set(job.location)) or (
            profile.remote_ok and job.remote_type == "remote"
        )
        checks.append(location_match)
        notes["location_match"] = location_match

    if profile.job_types:
        job_type_match = job.job_type in profile.job_types
        checks.append(job_type_match)
        notes["job_type_match"] = job_type_match

    if profile.min_compensation or profile.max_compensation:
        pref_min = profile.min_compensation or 0
        pref_max = profile.max_compensation or float("inf")
        job_min = job.compensation_min if job.compensation_min is not None else 0
        job_max = job.compensation_max if job.compensation_max is not None else float("inf")
        comp_overlap = job_max >= pref_min and job_min <= pref_max
        checks.append(comp_overlap)
        notes["compensation_overlap"] = comp_overlap

    if not checks:
        return 1.0, {"status": "no_applicable_checks"}

    return sum(checks) / len(checks), notes


def score_job_for_profile(profile: ProfileSnapshot, job: JobSnapshot) -> MatchResult:
    skill_score, skill_breakdown = _skill_coverage(profile, job)
    experience_score, experience_breakdown = _experience_fit(profile, job)
    eligibility_score, eligibility_breakdown, has_hard_failure = _eligibility_check(profile, job)
    preference_score, preference_breakdown = _preference_alignment(profile, job)

    raw_score = (
        skill_score
        + experience_score * EXPERIENCE_WEIGHT
        + eligibility_score * ELIGIBILITY_WEIGHT
        + preference_score * PREFERENCE_WEIGHT
    )
    score = round(min(100.0, max(0.0, raw_score * 100)), 1)

    if score >= STRONG_THRESHOLD:
        bucket = MatchBucket.strong
    elif score >= GOOD_THRESHOLD:
        bucket = MatchBucket.good
    elif score >= STRETCH_THRESHOLD:
        bucket = MatchBucket.stretch
    else:
        bucket = MatchBucket.weak

    # US-5.3 AC1: a hard eligibility failure caps the bucket at Stretch
    # regardless of raw score — the score itself is still shown honestly
    # (US-5.3 AC2: inform, don't gatekeep), just flagged.
    if has_hard_failure and bucket in (MatchBucket.strong, MatchBucket.good):
        bucket = MatchBucket.stretch

    breakdown = {
        "skills": skill_breakdown,
        "experience": experience_breakdown,
        "eligibility": eligibility_breakdown,
        "preferences": preference_breakdown,
        "eligibility_gap": has_hard_failure,
    }
    return MatchResult(score=score, bucket=bucket, breakdown=breakdown)


# --- DB-driven orchestration (used by the RQ tasks; kept separate from the
# pure scoring function above so that function stays trivially unit-testable
# without a database). ---


async def build_profile_snapshot(db: AsyncSession, user_id: uuid.UUID) -> ProfileSnapshot:
    profile_result = await db.execute(select(Profile).where(Profile.user_id == user_id))
    profile = profile_result.scalar_one_or_none()

    skills_result = await db.execute(
        select(UserSkill, Skill).join(Skill, Skill.id == UserSkill.skill_id).where(
            UserSkill.user_id == user_id
        )
    )
    skill_rows = skills_result.all()
    skill_ids = {row.UserSkill.skill_id for row in skill_rows}
    skill_names_by_id = {row.UserSkill.skill_id: row.Skill.canonical_name for row in skill_rows}

    pref_result = await db.execute(select(Preference).where(Preference.user_id == user_id))
    preference = pref_result.scalar_one_or_none()

    has_preferences_set = preference is not None and bool(
        preference.locations or preference.job_types or preference.min_compensation or preference.max_compensation
    )

    return ProfileSnapshot(
        skill_ids=skill_ids,
        skill_names_by_id=skill_names_by_id,
        total_experience_years=profile.total_experience_years if profile else None,
        has_education=bool(profile.education) if profile else False,
        locations=preference.locations if preference else [],
        remote_ok=preference.remote_ok if preference else True,
        job_types=preference.job_types if preference else [],
        min_compensation=preference.min_compensation if preference else None,
        max_compensation=preference.max_compensation if preference else None,
        has_preferences_set=has_preferences_set,
    )


async def build_job_snapshots(db: AsyncSession) -> dict[uuid.UUID, JobSnapshot]:
    jobs_result = await db.execute(select(Job).where(Job.status == JobStatus.live))
    jobs = list(jobs_result.scalars().all())

    job_skills_result = await db.execute(
        select(JobSkill, Skill).join(Skill, Skill.id == JobSkill.skill_id)
    )
    job_skills_by_job: dict[uuid.UUID, list[tuple[JobSkill, Skill]]] = {}
    for job_skill, skill in job_skills_result.all():
        job_skills_by_job.setdefault(job_skill.job_id, []).append((job_skill, skill))

    eligibility_result = await db.execute(select(JobEligibility))
    eligibility_by_job: dict[uuid.UUID, list[JobEligibility]] = {}
    for rule in eligibility_result.scalars().all():
        eligibility_by_job.setdefault(rule.job_id, []).append(rule)

    snapshots: dict[uuid.UUID, JobSnapshot] = {}
    for job in jobs:
        pairs = job_skills_by_job.get(job.id, [])
        required = [
            SkillRequirement(skill_id=s.id, name=s.canonical_name, weight=js.weight)
            for js, s in pairs
            if js.requirement_type == RequirementType.required
        ]
        preferred = [
            SkillRequirement(skill_id=s.id, name=s.canonical_name, weight=js.weight)
            for js, s in pairs
            if js.requirement_type == RequirementType.preferred
        ]
        rules = [
            EligibilityRule(
                rule_type=rule.rule_type.value, rule_value=rule.rule_value, is_hard=rule.is_hard
            )
            for rule in eligibility_by_job.get(job.id, [])
        ]

        snapshots[job.id] = JobSnapshot(
            required_skills=required,
            preferred_skills=preferred,
            experience_min=job.experience_min,
            experience_max=job.experience_max,
            eligibility_rules=rules,
            location=job.location,
            remote_type=job.remote_type.value,
            job_type=job.job_type.value,
            compensation_min=job.compensation_min,
            compensation_max=job.compensation_max,
        )
    return snapshots


async def compute_and_store_matches_for_user(db: AsyncSession, user_id: uuid.UUID) -> dict:
    """Recomputes every live job's match for one user and upserts the
    `Match` rows. Called by the RQ worker (`app.tasks.matching_tasks`),
    never inline on the request path.

    Returns ``{"count": int, "new_strong_job_ids": [uuid.UUID]}`` where
    ``new_strong_job_ids`` are jobs whose match is *newly* strong in this
    run — a brand-new strong row, or an existing row whose bucket
    transitioned into strong. The task wrapper fans these out to the
    instant-alerts queue (US-6.3 AC1: instant alerts are strong-fit only).
    """
    profile_snapshot = await build_profile_snapshot(db, user_id)
    job_snapshots = await build_job_snapshots(db)
    now = datetime.now(UTC)

    existing_result = await db.execute(select(Match).where(Match.user_id == user_id))
    existing_by_job = {m.job_id: m for m in existing_result.scalars().all()}

    new_strong_job_ids: list[uuid.UUID] = []
    for job_id, job_snapshot in job_snapshots.items():
        result = score_job_for_profile(profile_snapshot, job_snapshot)
        match = existing_by_job.get(job_id)
        if match is None:
            if result.bucket == MatchBucket.strong:
                new_strong_job_ids.append(job_id)
            db.add(
                Match(
                    user_id=user_id,
                    job_id=job_id,
                    score=result.score,
                    bucket=result.bucket,
                    breakdown_json=result.breakdown,
                    model_version=MODEL_VERSION,
                    computed_at=now,
                )
            )
        else:
            if result.bucket == MatchBucket.strong and match.bucket != MatchBucket.strong:
                new_strong_job_ids.append(job_id)
            match.score = result.score
            match.bucket = result.bucket
            match.breakdown_json = result.breakdown
            match.model_version = MODEL_VERSION
            match.computed_at = now

    await db.commit()
    return {"count": len(job_snapshots), "new_strong_job_ids": new_strong_job_ids}
