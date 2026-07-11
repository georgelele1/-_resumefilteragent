from __future__ import annotations

import os

from pydantic import BaseModel, Field

from .matcher import _score_weights
from .models import JobRequirement, MatchResult


class CriterionAssessment(BaseModel):
    criterion: str
    match_degree: float = Field(ge=0, le=1)
    evidence: list[str] = Field(default_factory=list)
    rationale: str


class SemanticBonusAssessment(BaseModel):
    assessments: list[CriterionAssessment]


RUBRIC = """你是招聘语义加分评审器。只评估指定的加分能力，不评估基础条件。
必须从工作经历或项目经历中寻找具体行为、职责、技术使用方式和结果证据。
评分标准：0=没有具体证据或仅在技能表出现；0.25=仅学习/浅层接触；0.5=在项目中实际使用但描述有限；
0.75=承担重要职责且有明确场景或结果；1=多次深度应用并有可验证的量化结果。
证据必须是简历原文短句。没有证据时 match_degree 必须为 0。不得因关键词出现直接给分。"""


def apply_semantic_bonus(result: MatchResult, job: JobRequirement) -> MatchResult:
    if not job.preferred_skills:
        result.bonus_score = 0.0
        result.score = result.base_score
        result.semantic_bonus_evaluated = True
        return result
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("语义加分需要设置 OPENAI_API_KEY。")

    from openai import OpenAI

    from .mcp_tools import get_resume_source_text

    source = get_resume_source_text(result.resume_id)
    model = os.getenv("SCORING_MODEL", os.getenv("ANALYSIS_MODEL", "gpt-5.4-mini"))
    response = OpenAI(api_key=api_key).responses.parse(
        model=model,
        instructions=RUBRIC,
        input=(
            f"岗位：{job.title}\n"
            f"待评估加分能力：{'、'.join(job.preferred_skills)}\n\n"
            "=== 简历原始文本 ===\n"
            f"{source['text']}"
        ),
        text_format=SemanticBonusAssessment,
    )
    parsed = response.output_parsed
    if parsed is None:
        raise RuntimeError("语义评分模型未返回结构化结果。")

    by_name = {item.criterion.strip().lower(): item for item in parsed.assessments}
    _, bonus_max = _score_weights(job)
    total_degree = 0.0
    semantic_reasons: list[str] = []
    for criterion in job.preferred_skills:
        assessment = by_name.get(criterion.strip().lower())
        degree = assessment.match_degree if assessment else 0.0
        total_degree += degree
        evidence = "；".join(assessment.evidence) if assessment and assessment.evidence else "无具体经历证据"
        rationale = assessment.rationale if assessment else "模型未返回该项评估"
        semantic_reasons.append(
            f"语义加分: {criterion} 匹配度 {degree:.0%}；证据: {evidence}；说明: {rationale}"
        )

    result.bonus_score = round(bonus_max * total_degree / len(job.preferred_skills), 1)
    result.score = round(result.base_score + result.bonus_score, 1)
    result.semantic_bonus_evaluated = True
    result.soft_score_reasons = [
        reason for reason in result.soft_score_reasons if not reason.startswith(("加分项:", "语义加分:", "评分汇总:"))
    ] + semantic_reasons + [
        f"评分汇总: 基础分 {result.base_score:.1f}/100 + 语义加分 {result.bonus_score:.1f}/{bonus_max:.1f} = {result.score:.1f}"
    ]
    result.reasons = result.hard_constraint_reasons + result.soft_score_reasons
    return result
