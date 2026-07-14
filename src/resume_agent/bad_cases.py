from __future__ import annotations

import json
import sqlite3
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BAD_CASE_DB = Path.cwd() / "data" / "bad_cases.db"

CATEGORY_LABELS = {
    "extraction_failure": "文档提取 / OCR 失败",
    "parsing_failure": "简历字段解析失败",
    "llm_review_failure": "LLM Schema 核验失败",
    "semantic_scoring_failure": "LLM 语义评分失败",
    "analysis_agent_failure": "分析智能体失败",
    "prompt_quality_issue": "Prompt 质量问题",
    "matching_quality_issue": "匹配结果问题",
}


def ensure_bad_case_db() -> None:
    BAD_CASE_DB.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS bad_cases (
                case_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                category TEXT NOT NULL,
                stage TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                source_file TEXT,
                resume_id TEXT,
                job_id TEXT,
                error_type TEXT NOT NULL,
                error_message TEXT NOT NULL,
                prompt_name TEXT,
                prompt_snapshot TEXT,
                model TEXT,
                context_json TEXT NOT NULL DEFAULT '{}',
                traceback_text TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_bad_cases_category ON bad_cases(category);
            CREATE INDEX IF NOT EXISTS idx_bad_cases_created_at ON bad_cases(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_bad_cases_status ON bad_cases(status);
            """
        )


def save_bad_case(
    *,
    category: str,
    stage: str,
    error: Exception,
    source_file: str | Path | None = None,
    resume_id: str | None = None,
    job_id: str | None = None,
    prompt_name: str | None = None,
    prompt_snapshot: str | None = None,
    model: str | None = None,
    context: dict[str, Any] | None = None,
) -> str:
    """Persist a sanitized processing failure for later debugging and evaluation."""
    if category not in CATEGORY_LABELS:
        raise ValueError(f"未知 bad case 类别: {category}")
    ensure_bad_case_db()
    case_id = uuid.uuid4().hex
    trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO bad_cases (
                case_id, created_at, category, stage, source_file, resume_id, job_id,
                error_type, error_message, prompt_name, prompt_snapshot, model,
                context_json, traceback_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                datetime.now(timezone.utc).isoformat(),
                category,
                stage,
                str(source_file) if source_file else None,
                resume_id,
                job_id,
                type(error).__name__,
                str(error),
                prompt_name,
                prompt_snapshot,
                model,
                json.dumps(context or {}, ensure_ascii=False, default=str),
                trace,
            ),
        )
    return case_id


def list_bad_cases(category: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    ensure_bad_case_db()
    clauses: list[str] = []
    params: list[str] = []
    if category:
        clauses.append("category = ?")
        params.append(category)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connect() as connection:
        rows = connection.execute(
            f"SELECT * FROM bad_cases{where} ORDER BY created_at DESC", params
        ).fetchall()
    return [dict(row) for row in rows]


def update_bad_case_status(case_id: str, status: str) -> None:
    if status not in {"open", "resolved", "ignored"}:
        raise ValueError(f"未知 bad case 状态: {status}")
    ensure_bad_case_db()
    with _connect() as connection:
        connection.execute("UPDATE bad_cases SET status = ? WHERE case_id = ?", (status, case_id))


def delete_bad_cases_for_resume(resume_id: str, source_files: list[str] | None = None) -> int:
    """Remove debugging records that can identify a resume being forgotten."""
    ensure_bad_case_db()
    files = [value for value in (source_files or []) if value]
    clauses = ["resume_id = ?"]
    params: list[str] = [resume_id]
    if files:
        clauses.append(f"source_file IN ({','.join('?' for _ in files)})")
        params.extend(files)
    with _connect() as connection:
        cursor = connection.execute(f"DELETE FROM bad_cases WHERE {' OR '.join(clauses)}", params)
        return cursor.rowcount


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(BAD_CASE_DB)
    connection.row_factory = sqlite3.Row
    return connection
