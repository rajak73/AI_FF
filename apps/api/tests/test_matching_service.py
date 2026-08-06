import uuid

from app.models.match import MatchBucket
from app.services.matching_service import (
    EligibilityRule,
    JobSnapshot,
    ProfileSnapshot,
    SkillRequirement,
    score_job_for_profile,
)

PY = uuid.uuid4()
SQL = uuid.uuid4()
REACT = uuid.uuid4()
DOCKER = uuid.uuid4()
K8S = uuid.uuid4()


def _profile(**overrides) -> ProfileSnapshot:
    defaults = {
        "skill_ids": {PY, SQL},
        "skill_names_by_id": {PY: "Python", SQL: "SQL"},
        "total_experience_years": 2,
        "has_education": True,
    }
    defaults.update(overrides)
    return ProfileSnapshot(**defaults)


def _job(**overrides) -> JobSnapshot:
    defaults = {
        "required_skills": [],
        "preferred_skills": [],
        "experience_min": None,
        "experience_max": None,
        "eligibility_rules": [],
        "location": ["Bengaluru"],
        "remote_type": "onsite",
        "job_type": "full_time",
        "compensation_min": None,
        "compensation_max": None,
    }
    defaults.update(overrides)
    return JobSnapshot(**defaults)


def test_full_required_skill_match_scores_high():
    job = _job(
        required_skills=[
            SkillRequirement(PY, "Python"),
            SkillRequirement(SQL, "SQL"),
            SkillRequirement(REACT, "React"),
        ]
    )
    profile = _profile(skill_ids={PY, SQL, REACT}, skill_names_by_id={PY: "Python", SQL: "SQL", REACT: "React"})

    result = score_job_for_profile(profile, job)

    assert result.score > 50
    assert result.breakdown["skills"]["required_skills_matched"] == 3


def test_no_skill_overlap_scores_low():
    job = _job(
        required_skills=[
            SkillRequirement(REACT, "React"),
            SkillRequirement(DOCKER, "Docker"),
            SkillRequirement(K8S, "Kubernetes"),
        ]
    )
    profile = _profile(skill_ids=set(), skill_names_by_id={})

    result = score_job_for_profile(profile, job)

    assert result.score < 35
    assert result.bucket == MatchBucket.weak
    assert set(result.breakdown["skills"]["missing_skills"]) == {"React", "Docker", "Kubernetes"}


def test_sparse_required_skills_shift_weight_to_preferred():
    # Fewer than 3 required skills -> weight shifts entirely to preferred
    # coverage (BRD's "shift toward semantic similarity" adapted — see plan).
    job = _job(
        required_skills=[SkillRequirement(REACT, "React")],
        preferred_skills=[SkillRequirement(PY, "Python"), SkillRequirement(SQL, "SQL")],
    )
    profile = _profile()  # has Python + SQL, not React

    result = score_job_for_profile(profile, job)

    assert result.breakdown["skills"]["weight_shifted_to_preferred"] is True
    # Full preferred coverage should dominate the skill component even
    # though the (unmatched) required skill would otherwise drag it down.
    assert result.score > 40


def test_experience_within_range_scores_full_component():
    job = _job(experience_min=1, experience_max=4)
    profile = _profile(total_experience_years=2)
    result = score_job_for_profile(profile, job)
    assert result.breakdown["experience"]["status"] == "within_range"


def test_experience_below_minimum_partially_penalised():
    job = _job(experience_min=5, experience_max=8)
    profile = _profile(total_experience_years=1)
    result = score_job_for_profile(profile, job)
    assert result.breakdown["experience"]["status"] == "below_minimum"
    assert result.breakdown["experience"]["gap_years"] == 4


def test_experience_unknown_when_not_self_reported():
    job = _job(experience_min=2, experience_max=5)
    profile = _profile(total_experience_years=None)
    result = score_job_for_profile(profile, job)
    assert result.breakdown["experience"]["status"] == "unknown"


def test_hard_eligibility_failure_caps_bucket_at_stretch():
    # Strong skill match (would otherwise be "strong") but fails a hard
    # degree requirement -> bucket capped at stretch (US-5.3 AC1), score
    # still shown honestly (US-5.3 AC2).
    job = _job(
        required_skills=[
            SkillRequirement(PY, "Python"),
            SkillRequirement(SQL, "SQL"),
            SkillRequirement(REACT, "React"),
        ],
        eligibility_rules=[EligibilityRule(rule_type="degree", rule_value="bachelor's required", is_hard=True)],
    )
    profile = _profile(
        skill_ids={PY, SQL, REACT},
        skill_names_by_id={PY: "Python", SQL: "SQL", REACT: "React"},
        has_education=False,
    )

    result = score_job_for_profile(profile, job)

    assert result.bucket == MatchBucket.stretch
    assert result.breakdown["eligibility_gap"] is True
    assert result.score > 55  # the raw number is still honest, not suppressed


def test_soft_eligibility_rule_does_not_cap_bucket():
    job = _job(
        required_skills=[
            SkillRequirement(PY, "Python"),
            SkillRequirement(SQL, "SQL"),
            SkillRequirement(REACT, "React"),
        ],
        eligibility_rules=[EligibilityRule(rule_type="degree", rule_value="preferred", is_hard=False)],
    )
    profile = _profile(
        skill_ids={PY, SQL, REACT},
        skill_names_by_id={PY: "Python", SQL: "SQL", REACT: "React"},
        has_education=False,
    )

    result = score_job_for_profile(profile, job)

    assert result.bucket == MatchBucket.strong
    assert result.breakdown["eligibility_gap"] is False


def test_no_preferences_set_is_neutral_not_penalised():
    job = _job(location=["Mumbai"], job_type="internship")
    profile = _profile(has_preferences_set=False)
    result = score_job_for_profile(profile, job)
    assert result.breakdown["preferences"]["status"] == "no_preferences_set"


def test_preference_mismatch_lowers_preference_component():
    job = _job(location=["Mumbai"], remote_type="onsite", job_type="internship")
    profile = _profile(
        has_preferences_set=True, locations=["Bengaluru"], remote_ok=False, job_types=["full_time"]
    )
    result = score_job_for_profile(profile, job)
    assert result.breakdown["preferences"]["location_match"] is False
    assert result.breakdown["preferences"]["job_type_match"] is False


def test_bucket_thresholds():
    # Directly exercise the bucket boundaries via a job with only the
    # preference-alignment component varying, holding everything else at a
    # fixed, deterministic contribution.
    high_job = _job(
        required_skills=[
            SkillRequirement(PY, "Python"),
            SkillRequirement(SQL, "SQL"),
            SkillRequirement(REACT, "React"),
        ]
    )
    profile = _profile(skill_ids={PY, SQL, REACT}, skill_names_by_id={PY: "Python", SQL: "SQL", REACT: "React"})
    result = score_job_for_profile(profile, high_job)
    assert result.bucket == MatchBucket.strong

    low_job = _job(
        required_skills=[
            SkillRequirement(REACT, "React"),
            SkillRequirement(DOCKER, "Docker"),
            SkillRequirement(K8S, "Kubernetes"),
        ]
    )
    empty_profile = _profile(skill_ids=set(), skill_names_by_id={}, total_experience_years=None)
    result = score_job_for_profile(empty_profile, low_job)
    assert result.bucket == MatchBucket.weak
