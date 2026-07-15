from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ResumeMetadata:
    resume_id: str
    candidate_name: str
    birth_date: str | None
    received_date: str
    domain: str
    source_file: str
    phone: str | None = None
    email: str | None = None
    original_filename: str | None = None
    source_sha256: str | None = None
    source_size_bytes: int | None = None
    source_mime_type: str | None = None
    extraction_method: str | None = None
    archived_at: str | None = None


@dataclass
class ResumeProfile:
    metadata: ResumeMetadata
    education_level: str | None = None
    graduation_year: int | None = None
    age: int | None = None
    work_years: float = 0
    skills: list[str] = field(default_factory=list)
    experiences: list[dict[str, Any]] = field(default_factory=list)
    raw_text: str = ""
    document_structure: dict[str, Any] = field(default_factory=dict)
    llm_review: dict[str, Any] = field(default_factory=dict)
    llm_review_meta: dict[str, Any] = field(default_factory=dict)
    timeline_validation: dict[str, Any] = field(default_factory=dict)
    capability_evidence: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class JobRequirement:
    job_id: str
    title: str
    domain: str
    min_education: str
    min_work_years: float
    required_skills: list[str]
    description: str = ""
    responsibilities: list[str] = field(default_factory=list)
    skill_requirements: dict[str, list[str]] = field(default_factory=dict)
    analysis_template: dict[str, Any] = field(default_factory=dict)
    min_age: int | None = None
    max_age: int | None = None
    preferred_skills: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    weights: dict[str, float] = field(
        default_factory=lambda: {
            "required_skills": 50,
            "preferred_skills": 20,
            "keywords": 20,
            "domain": 10,
        }
    )


@dataclass
class MatchResult:
    resume_id: str
    candidate_name: str
    phone: str | None
    email: str | None
    job_id: str
    job_title: str
    score: float
    base_score: float
    bonus_score: float
    semantic_bonus_evaluated: bool
    passed: bool
    hard_constraints_passed: bool
    hard_constraint_reasons: list[str]
    soft_score_reasons: list[str]
    reasons: list[str]
    resume_json_path: str
