from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import JobType, RemoteType
from app.models.skill import Skill, SkillStatus
from app.services.ingestion.base import RawJob
from app.services.ingestion.eligibility import ExtractedEligibilityRule, extract_eligibility_rules
from app.services.skill_service import normalise_text

BLOCK_TAG_RE = re.compile(
    r"</?(p|div|li|ul|ol|br|h[1-6])\b[^>]*>", re.IGNORECASE
)
TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
BULLET_LINE_RE = re.compile(r"^\s*[-•▪*]\s+")
EXPERIENCE_RANGE_RE = re.compile(r"(\d+)\s*[-–to]{1,4}\s*(\d+)\s*\+?\s*years?", re.IGNORECASE)
EXPERIENCE_PLUS_RE = re.compile(r"(\d+)\s*\+\s*years?", re.IGNORECASE)
REMOTE_KEYWORDS = ["remote", "work from home", "distributed team"]
HYBRID_KEYWORDS = ["hybrid"]
INTERNSHIP_KEYWORDS = ["internship", "intern"]
PART_TIME_KEYWORDS = ["part-time", "part time"]
APPRENTICESHIP_KEYWORDS = ["apprenticeship", "apprentice"]


def _keyword_present(keywords: list[str], haystack: str) -> bool:
    """Word-boundary match — a plain substring check would match "intern"
    inside "international"/"internal"/"internet", which real Greenhouse JD
    text hits constantly (confirmed live during P1 verification: a Lyft
    finance role was misclassified as an internship this way).
    """
    return any(re.search(rf"\b{re.escape(kw)}\b", haystack) for kw in keywords)


def strip_html(raw_html: str) -> str:
    # Some Greenhouse boards store the content field HTML-entity-encoded
    # (literal "&lt;p&gt;" instead of "<p>") — confirmed live on at least
    # one board during P1 verification. Unescape before tag stripping only
    # when the outer markup itself is entity-encoded; always unescaping
    # twice would corrupt raw HTML query strings like "&amp;region=" or
    # "&amp;copy=" via legacy semicolon-less HTML5 entities.
    is_entity_encoded = "<" not in raw_html and "&lt;" in raw_html.lower()
    decoded = html_lib.unescape(raw_html) if is_entity_encoded else raw_html

    # Block-level tags (p/li/br/...) become line breaks; inline tags
    # (b/strong/span/...) are stripped in place so bolded text mid-sentence
    # doesn't fragment into its own line.
    text = BLOCK_TAG_RE.sub("\n", decoded)
    text = TAG_RE.sub("", text)
    # Unescape entities after tag stripping so inner double-encoded text
    # (e.g. "&amp;nbsp;", "&amp;mdash;") is decoded while literal
    # angle-bracket text (e.g. "&lt;T&gt;") stays intact. WHITESPACE_RE
    # (\s+) runs per line to turn U+00A0 and other Unicode spaces into
    # plain ASCII spaces without collapsing newlines.
    text = html_lib.unescape(text)
    lines = [WHITESPACE_RE.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def normalise_company_name(name: str) -> str:
    return normalise_text(name)


def normalise_title(title: str) -> str:
    return normalise_text(title)


def infer_remote_type(location_text: str, description_text: str) -> RemoteType:
    haystack = f"{location_text} {description_text}".lower()
    if _keyword_present(REMOTE_KEYWORDS, haystack):
        return RemoteType.remote
    if _keyword_present(HYBRID_KEYWORDS, haystack):
        return RemoteType.hybrid
    return RemoteType.onsite


def infer_job_type(title: str, description_text: str) -> JobType:
    # Title alone decides internship/apprenticeship/part-time: description
    # prose routinely contains "international", "part of the team", etc.,
    # and a JD mentioning "our internship program" as a benefit shouldn't
    # reclassify an unrelated full-time role.
    haystack = title.lower()
    if _keyword_present(INTERNSHIP_KEYWORDS, haystack):
        return JobType.internship
    if _keyword_present(APPRENTICESHIP_KEYWORDS, haystack):
        return JobType.apprenticeship
    if _keyword_present(PART_TIME_KEYWORDS, haystack):
        return JobType.part_time
    return JobType.full_time


def extract_experience_range(description_text: str) -> tuple[int | None, int | None]:
    range_match = EXPERIENCE_RANGE_RE.search(description_text)
    if range_match:
        return int(range_match.group(1)), int(range_match.group(2))
    plus_match = EXPERIENCE_PLUS_RE.search(description_text)
    if plus_match:
        return int(plus_match.group(1)), None
    return None, None


def extract_responsibilities(description_text: str) -> list[str]:
    lines = description_text.splitlines()
    bullets = [BULLET_LINE_RE.sub("", line).strip() for line in lines if BULLET_LINE_RE.match(line)]
    return [b for b in bullets if b]


async def extract_skill_mentions(db: AsyncSession, description_text: str, limit: int = 25) -> list[Skill]:
    """JD text is prose, not a structured list, so — unlike resume skill
    extraction — this scans the *existing* taxonomy for mentions rather
    than splitting free text. Only `canonical` skills are matched (a
    `pending_review` skill hasn't been vetted, so it shouldn't silently
    start appearing as a job requirement everywhere it's substring-matched).
    """
    result = await db.execute(select(Skill).where(Skill.status == SkillStatus.canonical))
    all_skills = list(result.scalars().all())

    normalised_text = f" {normalise_text(description_text)} "
    matches = []
    for skill in all_skills:
        # Normalisation loses the punctuation that distinguishes R&D and Go-to-market.
        if skill.match_case:
            pattern = rf"(?<![\w&-]){re.escape(skill.canonical_name)}(?![\w&-])"
            exact_match = re.search(pattern, description_text) is not None
            candidates = skill.aliases
        else:
            exact_match = False
            candidates = [skill.canonical_name, *skill.aliases]
        if exact_match or any(f" {normalise_text(c)} " in normalised_text for c in candidates if c):
            matches.append(skill)
        if len(matches) >= limit:
            break
    return matches


@dataclass
class NormalisedJob:
    external_id: str
    company_name: str
    normalised_company_name: str
    title: str
    normalised_title: str
    description_raw: str
    responsibilities: list[str]
    location: list[str]
    remote_type: RemoteType
    job_type: JobType
    experience_min: int | None
    experience_max: int | None
    apply_url: str
    matched_skills: list[Skill]
    eligibility_rules: list[ExtractedEligibilityRule]


async def normalise_raw_job(db: AsyncSession, raw: RawJob) -> NormalisedJob:
    description_text = strip_html(raw.description_html)
    matched_skills = await extract_skill_mentions(db, description_text)

    return NormalisedJob(
        external_id=raw.external_id,
        company_name=raw.company_name,
        normalised_company_name=normalise_company_name(raw.company_name),
        title=raw.title,
        normalised_title=normalise_title(raw.title),
        description_raw=description_text,
        responsibilities=extract_responsibilities(description_text),
        location=[raw.location_text] if raw.location_text else [],
        remote_type=infer_remote_type(raw.location_text, description_text),
        job_type=infer_job_type(raw.title, description_text),
        experience_min=extract_experience_range(description_text)[0],
        experience_max=extract_experience_range(description_text)[1],
        apply_url=raw.apply_url,
        matched_skills=matched_skills,
        eligibility_rules=extract_eligibility_rules(description_text),
    )
