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


def test_strip_html_decodes_double_encoded_greenhouse_entities():
    html = "&lt;p&gt;Pay &amp;amp; perks&amp;nbsp;&amp;mdash; great&lt;/p&gt;"
    assert strip_html(html) == "Pay & perks — great"


def test_strip_html_normalises_nbsp_and_preserves_escaped_angle_brackets():
    html = (
        "&lt;p&gt;Use&amp;#160;&amp;nbsp;generics like &amp;lt;T&amp;gt;&lt;/p&gt;"
        "&lt;p&gt;&amp;nbsp;&lt;/p&gt;"
        "&lt;p&gt;Next line&lt;/p&gt;"
    )
    text = strip_html(html)
    assert "\u00a0" not in text
    assert text == "Use generics like <T>\nNext line"


def test_strip_html_handles_single_encoded_outer_tags_and_unicode_spaces():
    assert strip_html("&lt;p&gt;a&nbsp;b&lt;/p&gt;") == "a b"
    assert strip_html("&lt;p&gt;First&amp;#10;  Second&lt;/p&gt;") == "First\nSecond"
    assert strip_html("&lt;p&gt;A&amp;emsp;&amp;emsp;B&lt;/p&gt;") == "A B"


def test_strip_html_does_not_double_unescape_raw_html():
    raw_url = (
        "<p>Apply at https://example.com?a=1&amp;region=us&amp;copy=2&amp;section=3</p>"
    )
    assert strip_html(raw_url) == (
        "Apply at https://example.com?a=1&region=us&copy=2&section=3"
    )
    assert strip_html("<p>Use generics like &lt;T&gt;</p>") == "Use generics like <T>"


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


async def test_job_skill_mentions_distinguish_prose_from_skill_names(db_session):
    from app.db.seed import seed_skills

    await seed_skills(db_session)
    await db_session.flush()

    async def mentions(text):
        return {skill.canonical_name for skill in await extract_skill_mentions(db_session, text)}

    ambiguous = {"Go", "R", "Excel"}
    for prose in ("go-to-market", "Go-to-market", "go after new accounts", "R&D", "you'll excel at"):
        assert not ambiguous.intersection(await mentions(prose)), prose

    assert "Go" in await mentions("Experience with Go or Rust")
    assert "Go" in await mentions("Golang")
    assert {"R", "Python"} <= await mentions("R and python")
    assert "Excel" in await mentions("Advanced Excel")
    assert "Excel" in await mentions("microsoft excel")
