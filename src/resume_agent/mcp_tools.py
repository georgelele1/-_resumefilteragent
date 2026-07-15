from __future__ import annotations

from dataclasses import asdict
from pathlib import Path, PureWindowsPath
from typing import Any

from .matcher import (
    build_job_analysis_template,
    evaluate_hard_constraints,
    evaluate_score_components,
    match_resume,
)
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


# 当前文件路径：
# project_root/src/resume_agent/mcp_tools.py
#
# parents[0] = src/resume_agent
# parents[1] = src
# parents[2] = project_root
PROJECT_ROOT = Path(__file__).resolve().parents[2]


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
    path = _safe_document_path(
        file_path,
        {".pdf", ".png", ".jpg", ".jpeg", ".webp"},
    )

    from .vision_extractor import VisionResumeExtractor

    extractor = VisionResumeExtractor()

    if path.suffix.lower() == ".pdf":
        document = extractor.extract_pdf(path)
    else:
        document = extractor.extract_image(path)

    return _document_payload(document)


def _document_payload(document: Any) -> dict[str, Any]:
    return {
        "text": document.text,
        "blocks": [asdict(block) for block in document.blocks],
        "extraction_method": document.extraction_method,
        "warnings": document.warnings,
    }


def _safe_document_path(
    file_path: str,
    suffixes: set[str] | None = None,
) -> Path:
    """安全解析项目中的文档路径。

    支持以下路径形式：

    1. 当前项目相对路径
       data/resumes/raw/2026-07-11/resume.pdf

    2. 当前 macOS/Linux 项目绝对路径
       /Users/username/project/data/resumes/raw/resume.pdf

    3. 历史 Windows 绝对路径
       C:\\Users\\username\\project\\data\\resumes\\raw\\resume.pdf

    4. 其他电脑或旧项目目录中的 macOS/Linux 绝对路径
       /old/project/data/resumes/raw/resume.pdf

    所有路径最终都必须映射到当前项目目录中。
    """
    if file_path is None:
        raise ValueError("文件路径不能为空。")

    raw_path = str(file_path).strip()

    if not raw_path:
        raise ValueError("文件路径不能为空。")

    root = PROJECT_ROOT.resolve()

    # 检测 Windows 风格路径。
    #
    # 在 macOS 上，Path("C:\\Users\\...") 不会认为它是绝对路径，
    # 所以必须使用 PureWindowsPath 单独解析。
    windows_path = PureWindowsPath(raw_path)

    if windows_path.drive:
        path = _remap_historical_path(
            parts=windows_path.parts,
            original_path=raw_path,
            root=root,
        )
    else:
        candidate = Path(raw_path).expanduser()

        if candidate.is_absolute():
            resolved_candidate = candidate.resolve()

            # 路径已经位于当前项目目录中，直接使用。
            if (
                resolved_candidate == root
                or root in resolved_candidate.parents
            ):
                path = resolved_candidate

            # 路径是其他电脑或旧项目中的绝对路径，
            # 尝试从 data、exports 等目录开始映射。
            else:
                path = _remap_historical_path(
                    parts=resolved_candidate.parts,
                    original_path=raw_path,
                    root=root,
                )
        else:
            # 普通项目相对路径。
            path = (root / candidate).resolve()

    # 再次执行目录边界检查，防止 ../../ 等路径逃逸项目目录。
    if path != root and root not in path.parents:
        raise ValueError(
            "MCP 文档工具只允许访问当前项目目录中的文件。\n"
            f"项目目录: {root}\n"
            f"请求路径: {path}"
        )

    if not path.is_file():
        raise FileNotFoundError(
            "文件不存在。\n"
            f"原始记录路径: {raw_path}\n"
            f"映射后的路径: {path}"
        )

    if suffixes and path.suffix.lower() not in suffixes:
        supported = ", ".join(sorted(suffixes))

        raise ValueError(
            f"工具不支持该格式: {path.suffix.lower()}。"
            f"支持的格式: {supported}"
        )

    return path


def _remap_historical_path(
    parts: tuple[str, ...],
    original_path: str,
    root: Path,
) -> Path:
    """将其他系统或其他电脑中的历史路径映射到当前项目目录。

    例如：

    C:\\Users\\Georgelele\\OneDrive\\桌面\\简历筛查\\
    data\\resumes\\raw\\2026-07-11\\resume.txt

    将映射为：

    当前项目/data/resumes/raw/2026-07-11/resume.txt
    """
    normalized_parts = [
        str(part).strip("\\/")
        for part in parts
        if str(part).strip("\\/")
    ]

    # 按优先级查找项目内部的稳定目录。
    #
    # 大部分原始简历存储在 data 下；
    # 导出文件可能存储在 exports 下。
    anchors = (
        "data",
        "exports",
    )

    for anchor in anchors:
        anchor_index: int | None = None

        for index, part in enumerate(normalized_parts):
            if part.lower() == anchor:
                anchor_index = index
                break

        if anchor_index is None:
            continue

        relative_parts = normalized_parts[anchor_index:]
        relative_path = Path(*relative_parts)

        return (root / relative_path).resolve()

    raise ValueError(
        "无法将历史文件路径映射到当前项目。\n"
        "历史路径中必须包含 data 或 exports 目录。\n"
        f"历史路径: {original_path}"
    )


def _available_extraction_tools(suffix: str) -> list[str]:
    return {
        ".pdf": [
            "extract_document_with_pdfplumber",
            "extract_document_with_vision",
        ],
        ".docx": [
            "extract_document_with_pandoc",
        ],
        ".png": [
            "extract_document_with_vision",
        ],
        ".jpg": [
            "extract_document_with_vision",
        ],
        ".jpeg": [
            "extract_document_with_vision",
        ],
        ".webp": [
            "extract_document_with_vision",
        ],
    }.get(suffix, [])


def list_resume_dates() -> dict[str, Any]:
    if not PARSED_RESUME_DIR.exists():
        return {"dates": []}

    dates = sorted(
        [
            path.name
            for path in PARSED_RESUME_DIR.iterdir()
            if path.is_dir()
        ],
        reverse=True,
    )

    return {"dates": dates}


def fetch_resume_metadata(
    received_date: str | None = None,
    domain: str | None = None,
) -> dict[str, Any]:
    if received_date:
        roots = [PARSED_RESUME_DIR / received_date]
    else:
        roots = sorted(PARSED_RESUME_DIR.glob("*"))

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
                    "phone": metadata.get("phone"),
                    "email": metadata.get("email"),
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

    resume = read_json(path)
    backfill_derived_fields(resume)
    return {
        "resume": resume,
        "json_path": str(path),
    }


def get_resume_source_text(resume_id: str) -> dict[str, Any]:
    """读取原始本地简历，并返回供智能体审查的临时文本。"""
    path = _find_resume_path(resume_id)

    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")

    record = read_json(path)

    source_value = record.get("metadata", {}).get("source_file")

    if not source_value:
        raise ValueError(f"简历缺少原始文件路径: {resume_id}")

    source_path = _safe_document_path(source_value)

    expected_hash = record.get("metadata", {}).get("source_sha256")

    if expected_hash:
        actual_hash = file_sha256(source_path)

        if actual_hash != expected_hash:
            raise RuntimeError(
                "原始简历完整性校验失败，文件可能已被修改。\n"
                f"简历 ID: {resume_id}\n"
                f"文件路径: {source_path}"
            )

    from .extractor import extract_document

    document = extract_document(
        source_path,
        vision_mode="auto",
    )

    return {
        "resume_id": resume_id,
        "source_file": str(source_path),
        "text": document.text,
        "extraction_method": document.extraction_method,
        "warnings": document.warnings,
    }


def fetch_jobs() -> dict[str, Any]:
    return {
        "jobs": [
            asdict(job)
            for job in list_jobs()
        ]
    }


def get_job_json(job_id: str) -> dict[str, Any]:
    path = JOBS_DIR / f"{job_id}.json"

    if not path.exists():
        raise ValueError(f"未找到岗位: {job_id}")

    return {
        "job": read_json(path),
        "json_path": str(path),
    }


def update_job(job: dict[str, Any]) -> dict[str, Any]:
    from .models import JobRequirement
    from .storage import save_job

    payload = dict(job)

    if not payload.get("job_id"):
        raise ValueError("岗位 JSON 必须包含 job_id。")

    saved = JobRequirement(**payload)
    path = save_job(saved)

    return {
        "job": asdict(saved),
        "json_path": str(path),
    }


def get_job_analysis_template(job_id: str) -> dict[str, Any]:
    job = load_job(job_id)

    return {
        "template": build_job_analysis_template(job),
    }


def match_resume_to_job(
    resume_id: str,
    job_id: str,
    scoring_mode: str = "rules",
) -> dict[str, Any]:
    if scoring_mode not in {"rules", "llm"}:
        raise ValueError("scoring_mode 只支持 rules 或 llm。")
    path = _find_resume_path(resume_id)

    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")

    profile = _resume_profile_from_json(read_json(path))
    job = load_job(job_id)

    result = match_resume(profile, str(path), job)
    if scoring_mode == "llm" and result.hard_constraints_passed:
        from .semantic_scorer import apply_llm_soft_score

        apply_llm_soft_score(result, job)
    return {"scoring_mode": scoring_mode, "match": asdict(result)}


def evaluate_resume_constraints(
    resume_id: str,
    job_id: str,
) -> dict[str, Any]:
    path = _find_resume_path(resume_id)

    if path is None:
        raise ValueError(f"未找到简历: {resume_id}")

    profile = _resume_profile_from_json(read_json(path))
    job = load_job(job_id)

    hard_passed, hard_reasons = evaluate_hard_constraints(
        profile,
        job,
    )

    if not hard_passed:
        return {
            "hard_constraints_passed": False,
            "hard_constraint_reasons": hard_reasons,
            "soft_score": None,
            "soft_score_reasons": [],
        }

    base_score, bonus_score, soft_reasons = evaluate_score_components(
        profile,
        job,
    )

    total_score = base_score + bonus_score

    return {
        "hard_constraints_passed": True,
        "hard_constraint_reasons": hard_reasons,
        "base_score": round(base_score, 1),
        "bonus_score": round(bonus_score, 1),
        "total_score": round(total_score, 1),
        "soft_score": round(total_score, 1),
        "soft_score_reasons": soft_reasons,
    }


def match_date_to_job(
    received_date: str,
    job_id: str,
    export_passed: bool = True,
    scoring_mode: str = "rules",
) -> dict[str, Any]:
    if scoring_mode not in {"rules", "llm"}:
        raise ValueError("scoring_mode 只支持 rules 或 llm。")
    job = load_job(job_id)
    resumes = load_resumes_by_date(received_date)

    results = [
        match_resume(
            profile,
            str(path),
            job,
        )
        for profile, path in resumes
    ]
    if scoring_mode == "llm":
        from .semantic_scorer import apply_llm_soft_score

        for result in results:
            if result.hard_constraints_passed:
                apply_llm_soft_score(result, job)

    passed = [
        result
        for result in results
        if result.hard_constraints_passed
    ]

    payload: dict[str, Any] = {
        "received_date": received_date,
        "job_id": job_id,
        "scoring_mode": scoring_mode,
        "total": len(results),
        "passed_count": len(passed),
        "results": [
            asdict(result)
            for result in results
        ],
    }

    if export_passed:
        json_path, csv_path = save_match_export(
            received_date,
            job_id,
            passed,
        )

        payload["export_json_path"] = str(json_path)
        payload["export_csv_path"] = str(csv_path)

    return payload


def list_exports() -> dict[str, Any]:
    if not EXPORT_DIR.exists():
        return {"exports": []}

    exports = [
        {
            "name": path.name,
            "path": str(path),
            "size_bytes": path.stat().st_size,
        }
        for path in sorted(
            EXPORT_DIR.glob("matches_*.json"),
            reverse=True,
        )
    ]

    return {"exports": exports}


def _find_resume_path(resume_id: str) -> Path | None:
    if not PARSED_RESUME_DIR.exists():
        return None

    matches = list(
        PARSED_RESUME_DIR.glob(
            f"*/*/{resume_id}.json"
        )
    )

    return matches[0] if matches else None


def _resume_profile_from_json(
    data: dict[str, Any],
) -> ResumeProfile:
    # 使用副本，避免 pop("metadata") 修改 read_json 返回的原始数据。
    payload = dict(data)

    backfill_derived_fields(payload)

    metadata_payload = payload.pop("metadata", None)

    if not metadata_payload:
        raise ValueError("简历 JSON 缺少 metadata 字段。")

    metadata = ResumeMetadata(**metadata_payload)

    return ResumeProfile(
        metadata=metadata,
        **payload,
    )
