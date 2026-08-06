from app.models.skill import Skill, SkillStatus
from app.services.skill_service import match_or_create_skill, match_or_create_skills


async def _seed_react(db_session):
    skill = Skill(
        canonical_name="React",
        aliases=["react.js", "reactjs"],
        domain="software",
        status=SkillStatus.canonical,
    )
    db_session.add(skill)
    await db_session.flush()
    return skill


async def test_exact_alias_match_maps_to_canonical(db_session):
    react = await _seed_react(db_session)

    matched = await match_or_create_skill(db_session, "ReactJS")
    assert matched.id == react.id

    matched2 = await match_or_create_skill(db_session, "React.js")
    assert matched2.id == react.id


async def test_fuzzy_match_catches_near_misses(db_session):
    react = await _seed_react(db_session)

    matched = await match_or_create_skill(db_session, "Reactjss")  # typo
    assert matched.id == react.id


async def test_unmapped_skill_creates_pending_review_row(db_session):
    matched = await match_or_create_skill(db_session, "Quantum Basket Weaving")

    assert matched.status == SkillStatus.pending_review
    assert matched.canonical_name == "Quantum Basket Weaving"


async def test_batch_match_dedupes_within_batch(db_session):
    await _seed_react(db_session)

    matched = await match_or_create_skills(db_session, ["React", "react.js", "Python", "Python"])
    names = sorted(s.canonical_name for s in matched)

    assert names == ["Python", "React"]
