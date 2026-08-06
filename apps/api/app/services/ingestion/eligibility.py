from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.job_eligibility import EligibilityRuleType

# Best-effort, not exhaustive (BRD §4.2 AC3 explicitly accepts a low-confidence
# signal over silently dropping the requirement). A hard requirement needs an
# explicit "required"/"must"/"minimum" framing near a degree or years-of-
# experience phrase — softer phrasing ("preferred", "nice to have", "a plus")
# is intentionally left unflagged rather than guessed at.
# Negative lookbehind on "required"/"mandatory" excludes "not required",
# "isn't mandatory", etc. — a plain substring/word-boundary match on
# "required" alone would flag the opposite of a hard requirement.
NOT_BEFORE = r"(?<!not )(?<!n't )(?<!never )"
DEGREE_HARD_RE = re.compile(
    rf"\b(bachelor'?s?|master'?s?|b\.?tech|m\.?tech|degree)\b[^.\n]{{0,60}}"
    rf"{NOT_BEFORE}\b(required|is required|must have|mandatory|minimum requirement)\b",
    re.IGNORECASE,
)
DEGREE_HARD_REVERSE_RE = re.compile(
    rf"{NOT_BEFORE}\b(required|must have|mandatory)\b[^.\n]{{0,60}}"
    r"\b(bachelor'?s?|master'?s?|b\.?tech|m\.?tech|degree)\b",
    re.IGNORECASE,
)
EXPERIENCE_HARD_RE = re.compile(
    r"\b(minimum of|at least|must have)\s+(\d+)\+?\s*years?\b", re.IGNORECASE
)
EXPERIENCE_PLUS_REQUIRED_RE = re.compile(
    rf"\b(\d+)\+\s*years?[^.\n]{{0,30}}{NOT_BEFORE}\b(required|of experience required)\b",
    re.IGNORECASE,
)


@dataclass
class ExtractedEligibilityRule:
    rule_type: EligibilityRuleType
    rule_value: str
    is_hard: bool


def extract_eligibility_rules(description_text: str) -> list[ExtractedEligibilityRule]:
    rules: list[ExtractedEligibilityRule] = []

    degree_match = DEGREE_HARD_RE.search(description_text) or DEGREE_HARD_REVERSE_RE.search(
        description_text
    )
    if degree_match:
        rules.append(
            ExtractedEligibilityRule(
                rule_type=EligibilityRuleType.degree,
                rule_value=degree_match.group(0).strip(),
                is_hard=True,
            )
        )

    experience_match = EXPERIENCE_HARD_RE.search(
        description_text
    ) or EXPERIENCE_PLUS_REQUIRED_RE.search(description_text)
    if experience_match:
        years = next((g for g in experience_match.groups() if g and g.isdigit()), None)
        if years:
            rules.append(
                ExtractedEligibilityRule(
                    rule_type=EligibilityRuleType.experience,
                    rule_value=years,
                    is_hard=True,
                )
            )

    return rules
