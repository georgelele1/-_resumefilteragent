from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from .matcher import evaluate_hard_constraints, evaluate_soft_score, match_resume
from .models import ResumeMetadata, ResumeProfile
from .storage import (
    EXPORT_DIR,
    JOBS_DIR,
    PARSED_RESUME_DIR,
    list_jobs,
    load_job,
    load_resumes_by_date,
    read_json,
    save_match_export,
)


def list_resume_dates() -> dict[str, Any]:
    if not PARSED_RESUME_DIR.exists():
        return {"dates": []}
    dates = sorted([path.name for path in PARSED_RESUME_DIR.iterdir() if path.is_dir()], reverse=True)
    return {"dates": dates}


def fetch_resume_metadata(received_date: str | None = None, domain: str | None = None) -> dict[str, Any]:
    roots = [PARSED_RESUME_DIR / received_date] if received_date else sorted(PARSED_RESUME_DIR.glob("*"))
    rows: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            continue
        pattern = f"{domain}/*.json" if domain else "*/*.json"
        for path in sorted(root.glob(pattern)):
            data = read_json(path)
            metadata = data["metadata"]
            rows.append(
                {
                    "resume_id": metadata["resume_id"],
                    "candidate_name": metadata["candidate_name"],
                    "birth_date": metadata.get("birth_date"),
                    "received_date": metadata["received_date"],
                    "domain": metadata["domain"],
                    "education_level": data.get("education_level"),
                    "work_years": data.get("work_years", 0),
                    "skills": data.get("skills", []),
                    "json_path": str(path),
                }
            )
    return {"resumes": rows}


def get_resume_json(resume_id: str) -> dict[str, Any]:
    path = _find_resume_path(resume_id)
    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")
    return {"resume": read_json(path), "json_path": str(path)}


def fetch_jobs() -> dict[str, Any]:
    return {"jobs": [asdict(job) for job in list_jobs()]}


def get_job_json(job_id: str) -> dict[str, Any]:
    path = JOBS_DIR / f"{job_id}.json"
    if not path.exists():
        raise ValueError(f"未找到岗位: {job_id}")
    return {"job": read_json(path), "json_path": str(path)}


def match_resume_to_job(resume_id: str, job_id: str) -> dict[str, Any]:
    path = _find_resume_path(resume_id)
    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")
    profile = _resume_profile_from_json(read_json(path))
    job = load_job(job_id)
    return {"match": asdict(match_resume(profile, str(path), job))}


def evaluate_resume_constraints(resume_id: str, job_id: str) -> dict[str, Any]:
    path = _find_resume_path(resume_id)
    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")
    profile = _resume_profile_from_json(read_json(path))
    job = load_job(job_id)
    hard_passed, hard_reasons = evaluate_hard_constraints(profile, job)
    if not hard_passed:
        return {
            "hard_constraints_passed": False,
            "hard_constraint_reasons": hard_reasons,
            "soft_score": None,
            "soft_score_reasons": [],
        }
    soft_score, soft_reasons = evaluate_soft_score(profile, job)
    return {
        "hard_constraints_passed": True,
        "hard_constraint_reasons": hard_reasons,
        "soft_score": round(soft_score, 1),
        "soft_score_reasons": soft_reasons,
    }


def match_date_to_job(received_date: str, job_id: str, export_passed: bool = True) -> dict[str, Any]:
    job = load_job(job_id)
    resumes = load_resumes_by_date(received_date)
    results = [match_resume(profile, str(path), job) for profile, path in resumes]
    passed = [result for result in results if result.passed]
    payload: dict[str, Any] = {
        "received_date": received_date,
        "job_id": job_id,
        "total": len(results),
        "passed_count": len(passed),
        "results": [asdict(result) for result in results],
    }
    if export_passed:
        json_path, csv_path = save_match_export(received_date, job_id, passed)
        payload["export_json_path"] = str(json_path)
        payload["export_csv_path"] = str(csv_path)
    return payload


def list_exports() -> dict[str, Any]:
    if not EXPORT_DIR.exists():
        return {"exports": []}
    return {
        "exports": [
            {
                "name": path.name,
                "path": str(path),
                "size_bytes": path.stat().st_size,
            }
            for path in sorted(EXPORT_DIR.glob("matches_*.json"), reverse=True)
        ]
    }


def _find_resume_path(resume_id: str) -> Path | None:
    if not PARSED_RESUME_DIR.exists():
        return None
    matches = list(PARSED_RESUME_DIR.glob(f"*/*/{resume_id}.json"))
    return matches[0] if matches else None


def _resume_profile_from_json(data: dict[str, Any]) -> ResumeProfile:
    metadata = ResumeMetadata(**data.pop("metadata"))
    return ResumeProfile(metadata=metadata, **data)
