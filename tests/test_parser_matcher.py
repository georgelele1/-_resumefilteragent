from __future__ import annotations

from pathlib import Path

import pytest

from src.resume_agent.extractor import ExtractedDocument, _heading_level, _needs_vision, _pandoc_blocks, extract_document
from src.resume_agent.matcher import evaluate_hard_constraints, match_resume
from src.resume_agent.parser import (
    classify_domain,
    extract_age,
    extract_email,
    extract_name,
    extract_phone,
    parse_resume_document,
)


def test_text_extraction_and_parsing(tmp_path: Path) -> None:
    source = tmp_path / "resume.txt"
    source.write_text(
        "姓名: 李雷\n手机: +86 138-0000-1234\n邮箱: Li.Lei@example.com\n年龄: 29岁\n学历: 硕士\n毕业: 2020\n4年后端开发经验\n技能 Python SQL Redis",
        encoding="utf-8",
    )
    document = extract_document(source, vision_mode="off")
    profile = parse_resume_document(document, source, "2026-07-14")

    assert document.extraction_method == "plain_text"
    assert profile.metadata.candidate_name == "李雷"
    assert profile.metadata.phone == "13800001234"
    assert profile.metadata.email == "li.lei@example.com"
    assert profile.education_level == "硕士"
    assert profile.age == 29
    assert profile.work_years == 4
    assert {"Python", "SQL", "Redis"}.issubset(profile.skills)
    assert profile.document_structure["blocks"]


def test_parser_helpers_cover_unknown_and_contact_name() -> None:
    assert classify_domain("完全没有技术关键词") == "未分类"
    assert classify_domain("机器学习 NLP 推荐算法") == "算法工程"
    assert extract_age("年龄: 32岁") == 32
    assert extract_name("姓名: 王五\n电话: 13800000000") == "王五"
    assert extract_phone("联系电话：(021) 6123-4567") == "02161234567"
    assert extract_email("Email: USER+CV@Example.COM") == "user+cv@example.com"


def test_extractor_validation_and_structural_helpers(tmp_path: Path) -> None:
    unsupported = tmp_path / "resume.xyz"
    unsupported.write_text("content", encoding="utf-8")
    image = tmp_path / "resume.png"
    image.write_bytes(b"not-an-image")

    with pytest.raises(ValueError, match="OCR_MODE"):
        extract_document(unsupported, vision_mode="invalid")
    with pytest.raises(ValueError, match="暂不支持"):
        extract_document(unsupported, vision_mode="off")
    with pytest.raises(RuntimeError, match="必须启用视觉 OCR"):
        extract_document(image, vision_mode="off")

    blocks = _pandoc_blocks(
        [
            {"t": "Header", "c": [2, [], [{"t": "Str", "c": "经历"}]]},
            {"t": "Para", "c": [{"t": "Str", "c": "Python"}, {"t": "Space"}, {"t": "Str", "c": "开发"}]},
            {"t": "BulletList", "c": [[{"t": "Plain", "c": [{"t": "Str", "c": "Docker"}]}]]},
        ]
    )
    assert [block.type for block in blocks] == ["heading", "paragraph", "list_item"]
    assert blocks[1].text == "Python 开发"
    assert _needs_vision(ExtractedDocument(text="short")) is True
    assert _needs_vision(ExtractedDocument(text="足够长" * 40)) is False
    assert _heading_level("Heading 3") == 3
    assert _heading_level("Normal") is None


def test_matcher_passes_and_scores_qualified_candidate(profile, job) -> None:
    result = match_resume(profile, "resume.json", job)
    assert result.hard_constraints_passed is True
    assert result.passed is True
    assert result.base_score == 100
    assert result.bonus_score == 0
    assert result.score == 100
    assert any("学历满足" in reason for reason in result.reasons)


def test_matcher_rejects_hard_constraint_failure(profile, job) -> None:
    profile.education_level = "大专"
    profile.work_years = 1
    passed, reasons = evaluate_hard_constraints(profile, job)
    result = match_resume(profile, "resume.json", job)

    assert passed is False
    assert sum("硬约束失败" in reason for reason in reasons) >= 2
    assert result.score == 0
    assert result.soft_score_reasons == []
