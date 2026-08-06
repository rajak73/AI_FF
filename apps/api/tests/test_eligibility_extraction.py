from app.models.job_eligibility import EligibilityRuleType
from app.services.ingestion.eligibility import extract_eligibility_rules


def test_extracts_hard_degree_requirement():
    text = "A Bachelor's degree is required for this role."
    rules = extract_eligibility_rules(text)
    degree_rules = [r for r in rules if r.rule_type == EligibilityRuleType.degree]
    assert len(degree_rules) == 1
    assert degree_rules[0].is_hard is True


def test_extracts_hard_experience_requirement():
    text = "Candidates must have minimum of 5 years experience in backend systems."
    rules = extract_eligibility_rules(text)
    experience_rules = [r for r in rules if r.rule_type == EligibilityRuleType.experience]
    assert len(experience_rules) == 1
    assert experience_rules[0].rule_value == "5"
    assert experience_rules[0].is_hard is True


def test_soft_degree_mention_not_extracted_as_hard():
    text = "A degree in computer science is a plus but not required for exceptional candidates."
    rules = extract_eligibility_rules(text)
    # "not required" shouldn't trip the hard-requirement pattern.
    degree_rules = [r for r in rules if r.rule_type == EligibilityRuleType.degree]
    assert degree_rules == []


def test_no_requirements_mentioned_returns_empty():
    text = "We are a fast-growing team building delightful products for our users."
    assert extract_eligibility_rules(text) == []


def test_plus_years_required_pattern():
    text = "5+ years of experience required to be successful in this role."
    rules = extract_eligibility_rules(text)
    experience_rules = [r for r in rules if r.rule_type == EligibilityRuleType.experience]
    assert len(experience_rules) == 1
    assert experience_rules[0].rule_value == "5"
