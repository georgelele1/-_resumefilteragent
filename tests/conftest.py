from __future__ import annotations

from pathlib import Path
import socket

import pytest

from src.resume_agent.models import JobRequirement, ResumeMetadata, ResumeProfile


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make accidental paid model calls impossible in every test."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OCR_MODE", "off")
    monkeypatch.setenv("RESUME_RETENTION_DAYS", "36500")

    def reject_network(*_args, **_kwargs):
        raise RuntimeError("Network access is disabled during tests")

    monkeypatch.setattr(socket, "create_connection", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)


@pytest.fixture
def profile() -> ResumeProfile:
    return ResumeProfile(
        metadata=ResumeMetadata(
            resume_id="resume-001",
            candidate_name="张三",
            birth_date="1996-03-12",
            received_date="2026-07-14",
            domain="金融开发",
            source_file="resume.txt",
        ),
        education_level="本科",
        graduation_year=2018,
        age=30,
        work_years=5,
        skills=["Python", "SQL", "Redis", "Docker"],
        raw_text="金融支付风控接口高并发 Python SQL Redis Docker",
    )


@pytest.fixture
def job() -> JobRequirement:
    return JobRequirement(
        job_id="fintech-backend",
        title="金融后端工程师",
        domain="金融开发",
        min_education="本科",
        min_work_years=3,
        min_age=22,
        max_age=35,
        required_skills=["Python", "SQL", "Redis"],
        preferred_skills=["Docker"],
        keywords=["金融", "支付", "风控"],
    )


@pytest.fixture
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from src.resume_agent import bad_cases, storage

    data = tmp_path / "data"
    monkeypatch.setattr(storage, "ROOT", tmp_path)
    monkeypatch.setattr(storage, "DATA_DIR", data)
    monkeypatch.setattr(storage, "JOBS_DIR", data / "jobs")
    monkeypatch.setattr(storage, "RAW_RESUME_DIR", data / "resumes" / "raw")
    monkeypatch.setattr(storage, "PARSED_RESUME_DIR", data / "resumes" / "parsed")
    monkeypatch.setattr(storage, "EXPORT_DIR", tmp_path / "exports")
    monkeypatch.setattr(storage, "UPLOAD_DIR", data / "uploads")
    monkeypatch.setattr(bad_cases, "BAD_CASE_DB", data / "bad_cases.db")
    storage.ensure_dirs()
    return storage
