from __future__ import annotations

import os
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .extractor import ExtractedDocument
from .models import ResumeProfile


class EvidenceField(BaseModel):
    value: str | None = None
    confidence: float = Field(ge=0, le=1)
    evidence: str = ""


class EducationRecord(BaseModel):
    institution: str
    degree: str | None = None
    major: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    evidence: str
    confidence: float = Field(ge=0, le=1)
    recognition: Literal["high", "medium", "unknown"] = "unknown"
    recognition_reason: str = ""
    recognition_requires_external_verification: bool = True


class WorkRecord(BaseModel):
    company: str
    title: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    responsibilities: list[str] = Field(default_factory=list)
    evidence: str
    confidence: float = Field(ge=0, le=1)


class CapabilityEvidence(BaseModel):
    capability: str
    source_type: Literal["explicit", "inferred"]
    project_or_role: str
    evidence: str
    confidence: float = Field(ge=0, le=1)
    reasoning: str


class ResumeLLMReview(BaseModel):
    candidate_name: EvidenceField
    highest_education: EvidenceField
    education: list[EducationRecord] = Field(default_factory=list)
    work_history: list[WorkRecord] = Field(default_factory=list)
    capabilities: list[CapabilityEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


SYSTEM_PROMPT = """你是简历证据核验器。只依据输入的原文和 OCR/版面块提取信息，不使用外部知识补全事实。
教育和工作日期统一为 YYYY-MM 或 YYYY；“至今”原样保留。每项结论必须给出简短原文证据。
能力可以由项目职责推断，但必须标记 inferred，并说明推断链；禁止把未出现的技术写成能力。
学校认可度只能给候选判断：没有输入中的明确排名/认证证据时必须 requires_external_verification=true，
不得凭模型记忆给出具体世界排名。无法确认时使用 unknown。"""


def review_resume_with_llm(document: ExtractedDocument, profile: ResumeProfile) -> ResumeProfile:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("LLM 简历核验需要设置 OPENAI_API_KEY。")
    from openai import OpenAI

    model = os.getenv("RESUME_REVIEW_MODEL", "gpt-5.4-mini")
    max_tokens = int(os.getenv("RESUME_REVIEW_MAX_OUTPUT_TOKENS", "4000"))
    max_chars = int(os.getenv("RESUME_REVIEW_MAX_INPUT_CHARS", "24000"))
    if max_tokens < 1 or max_chars < 1:
        raise ValueError("RESUME_REVIEW_MAX_OUTPUT_TOKENS 和 RESUME_REVIEW_MAX_INPUT_CHARS 必须大于 0。")
    source = document.text[:max_chars]
    client = OpenAI(api_key=api_key)
    token_limit = max_tokens
    for attempt in range(2):
        try:
            response = client.responses.parse(
                model=model,
                max_output_tokens=token_limit,
                input=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"核验以下简历：\n\n{source}"},
                ],
                text_format=ResumeLLMReview,
            )
            break
        except ValidationError as exc:
            if attempt or not _is_truncated_json(exc):
                raise
            token_limit = min(max(token_limit * 2, 4000), 8000)
    if response.output_parsed is None:
        raise RuntimeError("LLM 未返回符合 Schema 的简历核验结果。")
    review = response.output_parsed
    timeline = validate_timeline(review, profile.metadata.received_date)
    usage = getattr(response, "usage", None)
    profile.llm_review = review.model_dump()
    profile.timeline_validation = timeline
    profile.capability_evidence = [item.model_dump() for item in review.capabilities]
    profile.llm_review_meta = {
        "model": model,
        "max_output_tokens": token_limit,
        "input_truncated": len(document.text) > max_chars,
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
    }
    if review.highest_education.value and review.highest_education.confidence >= 0.8:
        profile.education_level = review.highest_education.value
    if timeline["verified_work_years"] is not None:
        profile.work_years = timeline["verified_work_years"]
    return profile


def _is_truncated_json(exc: ValidationError) -> bool:
    """Return true only for structured output cut off before valid JSON ended."""
    return any(
        error.get("type") == "json_invalid"
        and "EOF while parsing" in str(error.get("ctx", {}).get("error", ""))
        for error in exc.errors()
    )


def validate_timeline(review: ResumeLLMReview, received_date: str) -> dict[str, object]:
    end_limit = _month(received_date) or date.today().replace(day=1)
    intervals: list[tuple[date, date]] = []
    warnings = list(review.warnings)
    for item in review.work_history:
        start = _month(item.start_date)
        end = end_limit if item.end_date in {"至今", "现在", "present", "Present"} else _month(item.end_date)
        if not start or not end:
            warnings.append(f"工作时间无法完整核验: {item.company}")
            continue
        if start > end:
            warnings.append(f"工作时间倒序: {item.company} {item.start_date}-{item.end_date}")
            continue
        intervals.append((start, min(end, end_limit)))
    months = set()
    for start, end in intervals:
        cursor = start
        while cursor <= end:
            months.add((cursor.year, cursor.month))
            cursor = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1)
    return {
        "verified_work_years": round(len(months) / 12, 1) if intervals else None,
        "verified_work_months": len(months),
        "warnings": warnings,
        "calculation": "合并重叠工作月份后计算，不重复累计并行经历。",
    }


def _month(value: str | None) -> date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            parsed = datetime.strptime(value, fmt)
            return date(parsed.year, parsed.month, 1)
        except ValueError:
            continue
    return None
