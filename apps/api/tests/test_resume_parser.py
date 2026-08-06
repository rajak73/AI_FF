import io

import docx

from app.services.resume_parser import (
    UnsupportedFileTypeError,
    _extract_education_entries,
    _split_list_block,
    _split_sections,
    extract_text,
    parse_resume,
)


def _make_docx(lines: list[str]) -> bytes:
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


SAMPLE_RESUME_LINES = [
    "Ananya Sharma",
    "ananya.sharma@example.com",
    "+91 9876543210",
    "Education",
    "B.Tech Computer Science, ABC Institute of Technology, 2024, CGPA 8.5/10",
    "Experience",
    "Software Engineering Intern at Foo Corp, Jun 2023 - Aug 2023",
    "Skills",
    "Python, React.js, SQL, Communication",
    "Projects",
    "Built a job-matching web app using FastAPI and Postgres",
    "Certifications",
    "AWS Certified Cloud Practitioner",
    "Languages",
    "English, Hindi",
]


def test_extract_text_from_docx():
    content = _make_docx(SAMPLE_RESUME_LINES)
    text = extract_text("resume.docx", content)
    assert "Ananya Sharma" in text
    assert "Python, React.js, SQL, Communication" in text


def test_extract_text_rejects_unsupported_extension():
    try:
        extract_text("resume.txt", b"hello")
        assert False, "expected UnsupportedFileTypeError"
    except UnsupportedFileTypeError:
        pass


def test_split_sections_groups_lines_under_headers():
    text = "\n".join(SAMPLE_RESUME_LINES)
    sections = _split_sections(text)

    assert "CGPA" in sections["education"] or "8.5" in sections["education"]
    assert "Python, React.js, SQL, Communication" == sections["skills"]
    assert "AWS Certified Cloud Practitioner" == sections["certifications"]


def test_split_list_block_handles_commas_and_bullets():
    assert _split_list_block("Python, React, SQL") == ["Python", "React", "SQL"]
    assert _split_list_block("- Python\n- React") == ["Python", "React"]


def test_extract_education_entries_flags_high_confidence_when_degree_and_year_present():
    result = _extract_education_entries(
        "B.Tech Computer Science, ABC Institute of Technology, 2024, CGPA 8.5/10"
    )
    assert result.confidence == "high"
    assert result.value[0]["degree"] == "b.tech"
    assert result.value[0]["year"] == 2024
    assert result.value[0]["cgpa"] == 8.5


def test_extract_education_entries_low_confidence_without_degree_keyword():
    result = _extract_education_entries("Some school I went to, no clear degree mentioned")
    assert result.confidence == "low"


def test_parse_resume_end_to_end_docx():
    content = _make_docx(SAMPLE_RESUME_LINES)
    draft = parse_resume("resume.docx", content)

    assert draft.email.value == "ananya.sharma@example.com"
    assert draft.email.confidence == "high"
    assert draft.phone.value is not None
    assert "Python" in draft.skills.value
    assert draft.education.confidence == "high"
    # Every field must carry a confidence flag so the caller can force
    # review before persisting (US-3.1 AC2/AC3) — never silently trusted.
    for field in (draft.full_name, draft.email, draft.phone, draft.education, draft.skills):
        assert field.confidence in ("high", "low")
