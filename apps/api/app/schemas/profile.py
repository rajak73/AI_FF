from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class EducationEntryIn(BaseModel):
    raw_text: str | None = None
    degree: str | None = None
    branch: str | None = None
    institution: str | None = None
    year: int | None = None
    cgpa: float | None = None
    percentage: float | None = None


class ExperienceEntryIn(BaseModel):
    raw_text: str | None = None
    title: str | None = None
    company: str | None = None
    start_date: str | None = None
    end_date: str | None = None


class SkillIn(BaseModel):
    name: str
    proficiency: str = "beginner"
    evidence_type: str = "none"


class ResumeFieldOut(BaseModel):
    value: object
    confidence: str


class ResumeDraftOut(BaseModel):
    full_name: ResumeFieldOut
    email: ResumeFieldOut
    phone: ResumeFieldOut
    education: ResumeFieldOut
    experience: ResumeFieldOut
    projects: ResumeFieldOut
    certifications: ResumeFieldOut
    languages: ResumeFieldOut
    skills: ResumeFieldOut
    resume_ref: str


class ProfileIn(BaseModel):
    full_name: str | None = None
    dob_year: int | None = None
    education: list[EducationEntryIn] = Field(default_factory=list)
    experience: list[ExperienceEntryIn] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    skills: list[SkillIn] = Field(default_factory=list)
    resume_ref: str | None = None
    total_experience_years: int | None = None


class ProfileSkillOut(BaseModel):
    name: str
    proficiency: str
    evidence_type: str


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    full_name: str | None
    dob_year: int | None
    education: list
    experience: list
    projects: list
    certifications: list
    languages: list
    skills: list[ProfileSkillOut] = Field(default_factory=list)
    resume_ref: str | None
    profile_strength: int
    total_experience_years: int | None


class ProfileStrengthOut(BaseModel):
    profile_strength: int
    top_actions: list[str]


class PreferenceIn(BaseModel):
    role_families: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    remote_ok: bool = True
    job_types: list[str] = Field(default_factory=list)
    min_compensation: int | None = None
    max_compensation: int | None = None
    availability_date: date | None = None
    relocate_ok: bool = False


class PreferenceOut(PreferenceIn):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
