from __future__ import annotations

import re

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.skill import Skill, SkillStatus

FUZZY_MATCH_THRESHOLD = 88


def normalise_text(raw: str) -> str:
    text = raw.strip().lower()
    text = re.sub(r"[^\w\s+#.]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


async def _all_skills(db: AsyncSession) -> list[Skill]:
    result = await db.execute(select(Skill))
    return list(result.scalars().all())


def _find_match(raw_text: str, skills: list[Skill]) -> Skill | None:
    normalised = normalise_text(raw_text)

    for skill in skills:
        if normalise_text(skill.canonical_name) == normalised:
            return skill
        if any(normalise_text(alias) == normalised for alias in skill.aliases):
            return skill

    best_skill: Skill | None = None
    best_score = 0.0
    for skill in skills:
        candidates = [skill.canonical_name, *skill.aliases]
        score = max(fuzz.ratio(normalised, normalise_text(c)) for c in candidates)
        if score > best_score:
            best_score = score
            best_skill = skill

    if best_skill is not None and best_score >= FUZZY_MATCH_THRESHOLD:
        return best_skill
    return None


async def match_or_create_skill(db: AsyncSession, raw_text: str) -> Skill:
    """Maps free text to a canonical Skill (US-3.2 AC1: "ReactJS"/"React.js"/
    "React" -> one node). Exact match on canonical name or alias wins; a
    fuzzy pass catches near-misses (typos, spacing); anything below the
    threshold is stored as a new `pending_review` row rather than dropped
    (US-3.2 AC2) so it can later be promoted by an admin (US-8.5).
    """
    skills = await _all_skills(db)
    match = _find_match(raw_text, skills)
    if match is not None:
        return match

    pending = Skill(canonical_name=raw_text.strip(), aliases=[], status=SkillStatus.pending_review)
    db.add(pending)
    await db.flush()
    return pending


async def match_or_create_skills(db: AsyncSession, raw_texts: list[str]) -> list[Skill]:
    """Batch version — fetches the taxonomy once and lets newly-created
    pending skills within this same batch also match later duplicates in
    the batch (e.g. a skill mentioned twice in one resume), rather than
    creating a fresh pending row per repetition.
    """
    skills = await _all_skills(db)
    seen_ids: set = set()
    matched: list[Skill] = []

    for raw_text in raw_texts:
        text = raw_text.strip()
        if not text:
            continue

        skill = _find_match(text, skills)
        if skill is None:
            skill = Skill(canonical_name=text, aliases=[], status=SkillStatus.pending_review)
            db.add(skill)
            await db.flush()
            skills.append(skill)

        if skill.id not in seen_ids:
            seen_ids.add(skill.id)
            matched.append(skill)

    return matched
