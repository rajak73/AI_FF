from app.models.skill import Skill, SkillStatus
from app.services.ingestion.normalizer import (
    extract_experience_range,
    extract_responsibilities,
    extract_skill_mentions,
    infer_job_type,
    infer_remote_type,
    strip_html,
)


def test_strip_html_removes_tags_and_entities():
    html = "<p>We build <b>great</b> products &amp; teams</p><ul><li>Ship fast</li></ul>"
    text = strip_html(html)
    assert "<" not in text
    assert "great products & teams" in text
    assert "Ship fast" in text


def test_infer_remote_type_detects_remote_and_hybrid():
    assert infer_remote_type("Remote - India", "").value == "remote"
    assert infer_remote_type("Bengaluru (Hybrid)", "").value == "hybrid"
    assert infer_remote_type("Bengaluru, India", "").value == "onsite"


def test_infer_job_type_detects_internship():
    assert infer_job_type("Software Engineering Intern", "").value == "internship"
    assert infer_job_type("Backend Engineer", "").value == "full_time"


def test_extract_experience_range_parses_common_phrasings():
    assert extract_experience_range("Requires 3-5 years of experience") == (3, 5)
    assert extract_experience_range("2+ years of experience needed") == (2, None)
    assert extract_experience_range("No experience mentioned here") == (None, None)


def test_extract_responsibilities_pulls_bullet_lines():
    text = "Responsibilities\n- Build APIs\n- Ship features\nSome prose line\n• Review PRs"
    bullets = extract_responsibilities(text)
    assert bullets == ["Build APIs", "Ship features", "Review PRs"]


async def test_extract_skill_mentions_matches_canonical_taxonomy_only(db_session):
    canonical = Skill(canonical_name="Python", aliases=["py"], status=SkillStatus.canonical)
    pending = Skill(canonical_name="Obscure Tool", aliases=[], status=SkillStatus.pending_review)
    db_session.add_all([canonical, pending])
    await db_session.flush()

    matches = await extract_skill_mentions(
        db_session, "We use Python and Obscure Tool every day here."
    )
    matched_names = {s.canonical_name for s in matches}

    assert "Python" in matched_names
    assert "Obscure Tool" not in matched_names  # pending skills aren't matched into JDs
