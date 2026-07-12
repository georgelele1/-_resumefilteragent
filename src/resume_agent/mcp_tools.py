from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from .matcher import build_job_analysis_template, evaluate_hard_constraints, evaluate_score_components, match_resume
from .models import ResumeMetadata, ResumeProfile
from .storage import (
    EXPORT_DIR,
    JOBS_DIR,
    PARSED_RESUME_DIR,
    backfill_derived_fields,
    file_sha256,
    list_jobs,
    load_job,
    load_resumes_by_date,
    read_json,
    save_match_export,
)


def inspect_resume_document(file_path: str) -> dict[str, Any]:
    path = _safe_document_path(file_path)
    suffix = path.suffix.lower()
    result: dict[str, Any] = {
        "file_path": str(path),
        "suffix": suffix,
        "size_bytes": path.stat().st_size,
        "available_tools": _available_extraction_tools(suffix),
    }
    if suffix == ".pdf":
        from .extractor import _extract_pdf_layout, _needs_vision

        layout = _extract_pdf_layout(path)
        result.update(
            text_char_count=len("".join(layout.text.split())),
            local_block_count=len(layout.blocks),
            vision_recommended=_needs_vision(layout),
        )
    return result


def extract_document_with_pdfplumber(file_path: str) -> dict[str, Any]:
    path = _safe_document_path(file_path, {".pdf"})
    from .extractor import _extract_pdf_layout

    return _document_payload(_extract_pdf_layout(path))


def extract_document_with_pandoc(file_path: str) -> dict[str, Any]:
    path = _safe_document_path(file_path, {".docx"})
    from .extractor import _extract_docx

    return _document_payload(_extract_docx(path))


def extract_document_with_vision(file_path: str) -> dict[str, Any]:
    path = _safe_document_path(file_path, {".pdf", ".png", ".jpg", ".jpeg", ".webp"})
    from .vision_extractor import VisionResumeExtractor

    extractor = VisionResumeExtractor()
    document = extractor.extract_pdf(path) if path.suffix.lower() == ".pdf" else extractor.extract_image(path)
    return _document_payload(document)


def _document_payload(document: Any) -> dict[str, Any]:
    return {
        "text": document.text,
        "blocks": [asdict(block) for block in document.blocks],
        "extraction_method": document.extraction_method,
        "warnings": document.warnings,
    }


def _safe_document_path(file_path: str, suffixes: set[str] | None = None) -> Path:
    path = Path(file_path).expanduser().resolve()
    root = Path.cwd().resolve()
    if path != root and root not in path.parents:
        raise ValueError("MCP 文档工具只允许访问当前项目目录中的文件。")
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在: {path}")
    if suffixes and path.suffix.lower() not in suffixes:
        raise ValueError(f"工具不支持该格式: {path.suffix.lower()}")
    return path


def _available_extraction_tools(suffix: str) -> list[str]:
    return {
        ".pdf": ["extract_document_with_pdfplumber", "extract_document_with_vision"],
        ".docx": ["extract_document_with_pandoc"],
        ".png": ["extract_document_with_vision"],
        ".jpg": ["extract_document_with_vision"],
        ".jpeg": ["extract_document_with_vision"],
        ".webp": ["extract_document_with_vision"],
    }.get(suffix, [])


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
            backfill_derived_fields(data)
            metadata = data["metadata"]
            rows.append(
                {
                    "resume_id": metadata["resume_id"],
                    "candidate_name": metadata["candidate_name"],
                    "birth_date": metadata.get("birth_date"),
                    "received_date": metadata["received_date"],
                    "domain": metadata["domain"],
                    "education_level": data.get("education_level"),
                    "age": data.get("age"),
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


def get_resume_source_text(resume_id: str) -> dict[str, Any]:
    """Read the local original resume and return transient text for agent review."""
    path = _find_resume_path(resume_id)
    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")
    record = read_json(path)
    source_value = record.get("metadata", {}).get("source_file")
    if not source_value:
        raise ValueError(f"简历缺少原始文件路径: {resume_id}")
    source_path = _safe_document_path(source_value)
    expected_hash = record.get("metadata", {}).get("source_sha256")
    if expected_hash and file_sha256(source_path) != expected_hash:
        raise RuntimeError(f"原始简历完整性校验失败，文件可能已被修改: {resume_id}")
    from .extractor import extract_document

    document = extract_document(source_path, vision_mode="auto")
    return {
        "resume_id": resume_id,
        "source_file": str(source_path),
        "text": document.text,
        "extraction_method": document.extraction_method,
        "warnings": document.warnings,
    }


def fetch_jobs() -> dict[str, Any]:
    return {"jobs": [asdict(job) for job in list_jobs()]}


def get_job_json(job_id: str) -> dict[str, Any]:
    path = JOBS_DIR / f"{job_id}.json"
    if not path.exists():
        raise ValueError(f"未找到岗位: {job_id}")
    return {"job": read_json(path), "json_path": str(path)}


def update_job(job: dict[str, Any]) -> dict[str, Any]:
    from .models import JobRequirement
    from .storage import save_job

    payload = dict(job)
    if not payload.get("job_id"):
        raise ValueError("岗位 JSON 必须包含 job_id。")
    saved = JobRequirement(**payload)
    path = save_job(saved)
    return {"job": asdict(saved), "json_path": str(path)}


def get_job_analysis_template(job_id: str) -> dict[str, Any]:
    job = load_job(job_id)
    return {"template": build_job_analysis_template(job)}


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
    base_score, bonus_score, soft_reasons = evaluate_score_components(profile, job)
    return {
        "hard_constraints_passed": True,
        "hard_constraint_reasons": hard_reasons,
        "base_score": round(base_score, 1),
        "bonus_score": round(bonus_score, 1),
        "total_score": round(base_score + bonus_score, 1),
        "soft_score": round(base_score + bonus_score, 1),
        "soft_score_reasons": soft_reasons,
    }


def match_date_to_job(received_date: str, job_id: str, export_passed: bool = True) -> dict[str, Any]:
    job = load_job(job_id)
    resumes = load_resumes_by_date(received_date)
    results = [match_resume(profile, str(path), job) for profile, path in resumes]
    passed = [result for result in results if result.hard_constraints_passed]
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
    backfill_derived_fields(data)
    metadata = ResumeMetadata(**data.pop("metadata"))
    return ResumeProfile(metadata=metadata, **data)
