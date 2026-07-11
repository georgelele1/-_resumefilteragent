from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import JobRequirement, MatchResult, ResumeProfile


ROOT = Path.cwd()
DATA_DIR = ROOT / "data"
JOBS_DIR = DATA_DIR / "jobs"
RAW_RESUME_DIR = DATA_DIR / "resumes" / "raw"
PARSED_RESUME_DIR = DATA_DIR / "resumes" / "parsed"
EXPORT_DIR = ROOT / "exports"


def ensure_dirs() -> None:
    for path in [JOBS_DIR, RAW_RESUME_DIR, PARSED_RESUME_DIR, EXPORT_DIR]:
        path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_job(job: JobRequirement) -> Path:
    ensure_dirs()
    path = JOBS_DIR / f"{job.job_id}.json"
    write_json(path, asdict(job))
    return path


def load_job(job_id: str) -> JobRequirement:
    data = read_json(JOBS_DIR / f"{job_id}.json")
    return JobRequirement(**data)


def list_jobs() -> list[JobRequirement]:
    ensure_dirs()
    return [JobRequirement(**read_json(path)) for path in sorted(JOBS_DIR.glob("*.json"))]


def archive_raw_resume(source: Path, resume_id: str, received_date: str) -> Path:
    ensure_dirs()
    target = RAW_RESUME_DIR / received_date / f"{resume_id}{source.suffix.lower()}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


def save_resume(profile: ResumeProfile) -> Path:
    ensure_dirs()
    meta = profile.metadata
    path = PARSED_RESUME_DIR / meta.received_date / meta.domain / f"{meta.resume_id}.json"
    write_json(path, asdict(profile))
    return path


def load_resumes_by_date(received_date: str) -> list[tuple[ResumeProfile, Path]]:
    root = PARSED_RESUME_DIR / received_date
    if not root.exists():
        return []

    results: list[tuple[ResumeProfile, Path]] = []
    for path in sorted(root.glob("*/*.json")):
        data = read_json(path)
        backfill_derived_fields(data)
        metadata = data.pop("metadata")
        from .models import ResumeMetadata

        results.append((ResumeProfile(metadata=ResumeMetadata(**metadata), **data), path))
    return results


def save_match_export(received_date: str, job_id: str, results: list[MatchResult]) -> tuple[Path, Path]:
    ensure_dirs()
    json_path = EXPORT_DIR / f"matches_{received_date}_{job_id}.json"
    csv_path = EXPORT_DIR / f"matches_{received_date}_{job_id}.csv"
    write_json(json_path, [asdict(result) for result in results])

    lines = [
        "resume_id,candidate_name,job_id,job_title,base_score,bonus_score,score,passed,hard_constraints_passed,resume_json_path"
    ]
    for result in results:
        lines.append(
            ",".join(
                [
                    result.resume_id,
                    result.candidate_name,
                    result.job_id,
                    result.job_title,
                    f"{getattr(result, 'base_score', result.score):.1f}",
                    f"{getattr(result, 'bonus_score', 0.0):.1f}",
                    f"{result.score:.1f}",
                    str(result.passed).lower(),
                    str(result.hard_constraints_passed).lower(),
                    result.resume_json_path,
                ]
            )
        )
    csv_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, csv_path


def _backfill_age(data: dict[str, Any]) -> None:
    if data.get("age") is not None:
        return
    from .parser import extract_age

    data["age"] = extract_age(data.get("raw_text", ""))


def backfill_derived_fields(data: dict[str, Any]) -> None:
    _backfill_age(data)
    metadata = data.get("metadata", {})
    current_name = str(metadata.get("candidate_name") or "")
    if current_name and not _looks_like_title_name(current_name):
        return
    from .parser import extract_name

    parsed_name = extract_name(data.get("raw_text", ""))
    if parsed_name and not _looks_like_title_name(parsed_name):
        metadata["candidate_name"] = parsed_name


def _looks_like_title_name(value: str) -> bool:
    return any(token in value for token in ["项目", "Agent", "AI-", "系统", "应用", "开发"])
