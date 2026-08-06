from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import docx
import pdfplumber

SECTION_HEADERS = {
    "education": ["education", "academic background", "academics"],
    "experience": ["experience", "work experience", "employment history", "internships"],
    "projects": ["projects", "personal projects", "academic projects"],
    "certifications": ["certifications", "certificates", "licenses"],
    "skills": ["skills", "technical skills", "skill set", "core competencies"],
    "languages": ["languages"],
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+91[-\s]?)?[6-9]\d{9}")
YEAR_RE = re.compile(r"(19|20)\d{2}")
CGPA_RE = re.compile(r"(\d(?:\.\d{1,2})?)\s*(?:/\s*10|\s*cgpa)", re.IGNORECASE)
PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d{1,2})?)\s*%")
DEGREE_KEYWORDS = [
    "b.tech", "btech", "b.e", "be", "bachelor", "m.tech", "mtech", "master",
    "b.sc", "bsc", "m.sc", "msc", "mba", "bba", "bca", "mca", "phd", "diploma",
]


class UnsupportedFileTypeError(Exception):
    pass


@dataclass
class ExtractedField:
    value: object
    confidence: str  # "high" | "low"


@dataclass
class ResumeDraft:
    full_name: ExtractedField
    email: ExtractedField
    phone: ExtractedField
    education: ExtractedField
    experience: ExtractedField
    projects: ExtractedField
    certifications: ExtractedField
    languages: ExtractedField
    skills: ExtractedField
    raw_sections: dict = field(default_factory=dict)


def extract_text(filename: str, content: bytes) -> str:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    if lower.endswith(".docx"):
        document = docx.Document(io.BytesIO(content))
        return "\n".join(p.text for p in document.paragraphs)
    raise UnsupportedFileTypeError(f"Unsupported file type: {filename}")


def _split_sections(text: str) -> dict[str, str]:
    lines = [line.strip() for line in text.splitlines()]
    sections: dict[str, list[str]] = {key: [] for key in SECTION_HEADERS}
    sections["_preamble"] = []
    current = "_preamble"

    for line in lines:
        stripped_lower = line.strip().lower().rstrip(":")
        matched_section = None
        for section, headers in SECTION_HEADERS.items():
            if stripped_lower in headers:
                matched_section = section
                break
        if matched_section:
            current = matched_section
            continue
        sections[current].append(line)

    return {key: "\n".join(v).strip() for key, v in sections.items()}


def _extract_name(preamble: str) -> ExtractedField:
    for line in preamble.splitlines():
        candidate = line.strip()
        if not candidate or EMAIL_RE.search(candidate) or PHONE_RE.search(candidate):
            continue
        # Heuristic: a short, mostly-alphabetic line near the top is likely the name.
        if 2 <= len(candidate.split()) <= 5 and re.match(r"^[A-Za-z.\s]+$", candidate):
            return ExtractedField(value=candidate, confidence="low")
    return ExtractedField(value=None, confidence="low")


def _extract_education_entries(section_text: str) -> ExtractedField:
    entries = []
    confidence = "low"
    for block in re.split(r"\n{1,2}", section_text):
        if not block.strip():
            continue
        degree = next((kw for kw in DEGREE_KEYWORDS if kw in block.lower()), None)
        year_match = YEAR_RE.search(block)
        cgpa_match = CGPA_RE.search(block)
        percent_match = PERCENT_RE.search(block)

        entry_confidence = "high" if degree and year_match else "low"
        if entry_confidence == "high":
            confidence = "high"

        entries.append(
            {
                "raw_text": block.strip(),
                "degree": degree,
                "year": int(year_match.group(0)) if year_match else None,
                "cgpa": float(cgpa_match.group(1)) if cgpa_match else None,
                "percentage": float(percent_match.group(1)) if percent_match else None,
                "confidence": entry_confidence,
            }
        )
    return ExtractedField(value=entries, confidence=confidence)


def _split_list_block(section_text: str) -> list[str]:
    if not section_text.strip():
        return []
    # Handles comma-, bullet-, and newline-separated skill/language lists.
    normalised = re.sub(r"[•▪·|]", ",", section_text)
    parts = re.split(r"[,\n]", normalised)
    return [p.strip(" -\t") for p in parts if p.strip(" -\t")]


def _split_free_text_entries(section_text: str) -> list[str]:
    blocks = [b.strip() for b in re.split(r"\n{1,2}", section_text) if b.strip()]
    return blocks


def parse_resume(filename: str, content: bytes) -> ResumeDraft:
    """Deterministic extraction (no LLM call): pdfplumber/python-docx for
    text, then heuristic section-splitting + regex. Every field carries a
    confidence flag — the caller (profile router) must still require user
    confirmation before persisting (US-3.1 AC2/AC3), since this is
    best-effort, not authoritative.
    """
    text = extract_text(filename, content)
    sections = _split_sections(text)

    email_match = EMAIL_RE.search(text)
    phone_match = PHONE_RE.search(text)

    return ResumeDraft(
        full_name=_extract_name(sections["_preamble"]),
        email=ExtractedField(
            value=email_match.group(0) if email_match else None,
            confidence="high" if email_match else "low",
        ),
        phone=ExtractedField(
            value=phone_match.group(0) if phone_match else None,
            confidence="high" if phone_match else "low",
        ),
        education=_extract_education_entries(sections["education"]),
        experience=ExtractedField(
            value=_split_free_text_entries(sections["experience"]), confidence="low"
        ),
        projects=ExtractedField(
            value=_split_free_text_entries(sections["projects"]), confidence="low"
        ),
        certifications=ExtractedField(
            value=_split_list_block(sections["certifications"]), confidence="low"
        ),
        languages=ExtractedField(value=_split_list_block(sections["languages"]), confidence="low"),
        skills=ExtractedField(value=_split_list_block(sections["skills"]), confidence="low"),
        raw_sections=sections,
    )
