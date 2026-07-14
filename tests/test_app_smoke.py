from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app


def test_app_helpers_rank_and_format(profile, job) -> None:
    from src.resume_agent.matcher import match_resume

    first = match_resume(profile, "first.json", job)
    second_profile = replace(profile, metadata=replace(profile.metadata, resume_id="resume-002", candidate_name="李四"))
    second = match_resume(second_profile, "second.json", job)
    second.score = 90

    primary, reserve = app.split_primary_and_reserve_candidates([second, first], 1, 50)
    assert primary[0].resume_id == "resume-001"
    assert reserve[0].resume_id == "resume-002"
    assert app.parse_comma_separated_items("Python， SQL, Redis") == ["Python", "SQL", "Redis"]
    assert app.parse_nonempty_lines("第一条\n\n 第二条") == ["第一条", "第二条"]
    assert app.format_age_requirement(job) == "22-35"

    setattr(first, "semantic_scoring_failed", True)
    primary, _ = app.split_primary_and_reserve_candidates([first, second], 1, 0)
    assert primary[0].resume_id == "resume-002"


def test_upload_path_is_confined_to_date_directory(tmp_path: Path) -> None:
    directory = tmp_path / "data" / "uploads" / "2026-07-14"
    directory.mkdir(parents=True)
    assert app.safe_upload_path(directory, "../../app.py") == directory / "app.py"
    assert app.safe_upload_path(directory, "..\\..\\resume.txt") == directory / "resume.txt"


@pytest.mark.ui
def test_streamlit_app_starts_without_exceptions() -> None:
    tested = AppTest.from_file("app.py", default_timeout=20).run()
    assert not tested.exception
    assert len(tested.tabs) == 6
    assert any("简历筛查智能体" in title.value for title in tested.title)
