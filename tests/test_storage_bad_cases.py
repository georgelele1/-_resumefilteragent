from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from src.resume_agent import bad_cases
from src.resume_agent.matcher import match_resume


def test_storage_round_trip_and_export(isolated_storage, tmp_path: Path, profile, job) -> None:
    storage = isolated_storage
    source = tmp_path / "incoming.txt"
    source.write_text("resume source", encoding="utf-8")

    storage.save_job(job)
    assert storage.load_job(job.job_id) == job
    raw_path = storage.archive_raw_resume(source, profile.metadata.resume_id, profile.metadata.received_date)
    storage.attach_source_provenance(profile, source, raw_path, "plain_text")
    parsed_path = storage.save_resume(profile)

    records = storage.load_resumes_by_date("2026-07-14")
    assert len(records) == 1
    assert records[0][0].metadata.source_sha256 == storage.file_sha256(raw_path)
    result = match_resume(records[0][0], str(parsed_path), job)
    json_path, csv_path = storage.save_match_export("2026-07-14", job.job_id, [result])
    assert json.loads(json_path.read_text(encoding="utf-8"))[0]["resume_id"] == "resume-001"
    assert "resume-001" in csv_path.read_text(encoding="utf-8")

    deleted = storage.delete_resume("resume-001")
    assert len(deleted["deleted"]) == 2
    assert not parsed_path.exists()
    assert not raw_path.exists()


def test_bad_case_lifecycle(isolated_storage) -> None:
    try:
        raise ValueError("schema parsing failed")
    except ValueError as error:
        case_id = bad_cases.save_bad_case(
            category="llm_review_failure",
            stage="llm_schema_review",
            error=error,
            resume_id="resume-001",
            prompt_name="review-v1",
            prompt_snapshot="Only use evidence.",
            model="mock-model",
            context={"attempt": 1},
        )

    rows = bad_cases.list_bad_cases("llm_review_failure", "open")
    assert rows[0]["case_id"] == case_id
    assert json.loads(rows[0]["context_json"]) == {"attempt": 1}
    assert "ValueError" in rows[0]["traceback_text"]
    bad_cases.update_bad_case_status(case_id, "resolved")
    assert bad_cases.list_bad_cases(status="resolved")[0]["status"] == "resolved"


def test_retention_purges_only_resumes_older_than_window(isolated_storage, tmp_path: Path, profile) -> None:
    storage = isolated_storage
    source = tmp_path / "old-resume.txt"
    source.write_text("old resume", encoding="utf-8")
    profile.metadata.received_date = "2026-06-01"
    profile.metadata.original_filename = source.name
    raw_path = storage.archive_raw_resume(source, profile.metadata.resume_id, profile.metadata.received_date)
    storage.attach_source_provenance(profile, source, raw_path, "plain_text")
    storage.save_resume(profile)
    upload_path = storage.UPLOAD_DIR / profile.metadata.received_date / source.name
    upload_path.parent.mkdir(parents=True)
    upload_path.write_text("upload copy", encoding="utf-8")
    result_match = match_resume(profile, "old.json", profile_job())
    json_export, csv_export = storage.save_match_export("old", "job", [result_match])
    bad_cases.save_bad_case(
        category="parsing_failure",
        stage="test",
        error=ValueError("old failure"),
        resume_id=profile.metadata.resume_id,
        source_file=raw_path,
    )

    result = storage.purge_expired_resumes(10, today=date(2026, 7, 14))

    assert result["cutoff_date"] == "2026-07-04"
    assert result["purged"][0]["resume_id"] == profile.metadata.resume_id
    assert not raw_path.exists()
    assert not upload_path.exists()
    assert storage.iter_resume_records() == []
    assert json.loads(json_export.read_text(encoding="utf-8")) == []
    assert profile.metadata.resume_id not in csv_export.read_text(encoding="utf-8")
    assert bad_cases.list_bad_cases() == []


def test_retention_rejects_invalid_window(isolated_storage) -> None:
    import pytest

    with pytest.raises(ValueError, match="大于 0"):
        isolated_storage.purge_expired_resumes(0)


def test_delete_never_follows_tampered_source_outside_raw_storage(isolated_storage, tmp_path: Path, profile) -> None:
    storage = isolated_storage
    protected = tmp_path / "app.py"
    protected.write_text("do not delete", encoding="utf-8")
    profile.metadata.source_file = str(protected)
    storage.save_resume(profile)

    storage.delete_resume(profile.metadata.resume_id)

    assert protected.read_text(encoding="utf-8") == "do not delete"


def profile_job():
    from src.resume_agent.models import JobRequirement

    return JobRequirement(
        job_id="job",
        title="Test",
        domain="金融开发",
        min_education="本科",
        min_work_years=0,
        required_skills=[],
    )
