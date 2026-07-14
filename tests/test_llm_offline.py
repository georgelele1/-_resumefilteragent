from __future__ import annotations

import sys
import types

import pytest

from src.resume_agent.extractor import ExtractedDocument
from src.resume_agent.llm_resume_workflow import (
    CapabilityEvidence,
    EducationRecord,
    EvidenceField,
    ResumeLLMReview,
    WorkRecord,
    review_resume_with_llm,
)
from src.resume_agent.matcher import match_resume
from src.resume_agent.semantic_scorer import CriterionAssessment, SemanticBonusAssessment, apply_semantic_bonus


class FakeResponses:
    def __init__(self, parsed):
        self.parsed = parsed
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        usage = types.SimpleNamespace(input_tokens=100, output_tokens=50, total_tokens=150)
        return types.SimpleNamespace(output_parsed=self.parsed, usage=usage)


def install_fake_openai(monkeypatch: pytest.MonkeyPatch, parsed) -> FakeResponses:
    responses = FakeResponses(parsed)
    client = types.SimpleNamespace(responses=responses)
    module = types.ModuleType("openai")
    module.OpenAI = lambda **_: client
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-never-sent")
    return responses


@pytest.mark.llm
def test_llm_resume_review_uses_mock_and_tracks_tokens(monkeypatch, profile) -> None:
    review = ResumeLLMReview(
        candidate_name=EvidenceField(value="张三", confidence=1, evidence="姓名：张三"),
        highest_education=EvidenceField(value="硕士", confidence=0.9, evidence="硕士"),
        education=[EducationRecord(institution="测试大学", degree="硕士", evidence="测试大学 硕士", confidence=0.9)],
        work_history=[WorkRecord(company="测试公司", start_date="2020-01", end_date="2023-12", evidence="2020-2023", confidence=0.9)],
        capabilities=[CapabilityEvidence(capability="Python", source_type="explicit", project_or_role="后端", evidence="Python API", confidence=0.9, reasoning="直接证据")],
    )
    responses = install_fake_openai(monkeypatch, review)
    updated = review_resume_with_llm(ExtractedDocument(text="测试简历"), profile)

    assert updated.education_level == "硕士"
    assert updated.work_years == 4
    assert updated.llm_review_meta["total_tokens"] == 150
    assert len(responses.calls) == 1


@pytest.mark.llm
def test_semantic_bonus_uses_mock_without_network(monkeypatch, profile, job) -> None:
    assessment = SemanticBonusAssessment(
        assessments=[CriterionAssessment(criterion="Docker", match_degree=0.75, evidence=["Docker 部署"], rationale="项目证据")]
    )
    responses = install_fake_openai(monkeypatch, assessment)
    monkeypatch.setattr(
        "src.resume_agent.mcp_tools.get_resume_source_text",
        lambda _resume_id: {"text": "使用 Docker 部署支付服务"},
    )
    result = match_resume(profile, "resume.json", job)
    apply_semantic_bonus(result, job)

    assert result.semantic_bonus_evaluated is True
    assert result.bonus_score == 15
    assert result.score == 115
    assert len(responses.calls) == 1


@pytest.mark.llm
def test_llm_workflows_refuse_to_run_without_key(profile, job) -> None:
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        review_resume_with_llm(ExtractedDocument(text="resume"), profile)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        apply_semantic_bonus(match_resume(profile, "resume.json", job), job)
