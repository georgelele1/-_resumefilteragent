from __future__ import annotations

from pydantic import BaseModel, Field


class ResumeMetadataQuery(BaseModel):
    received_date: str | None = Field(default=None, description="简历收到日期，格式 YYYY-MM-DD")
    domain: str | None = Field(default=None, description="简历领域分类，例如 金融开发")


class ResumeLookupInput(BaseModel):
    resume_id: str = Field(description="简历唯一 ID")


class JobLookupInput(BaseModel):
    job_id: str = Field(description="岗位唯一 ID")


class JobUpdateInput(BaseModel):
    job: dict = Field(description="完整岗位 JSON，必须包含 job_id、title、domain、min_education、min_work_years、required_skills")


class ResumeJobMatchInput(BaseModel):
    resume_id: str = Field(description="简历唯一 ID")
    job_id: str = Field(description="岗位唯一 ID")
    scoring_mode: str = Field(default="rules", description="软评分模式：rules（本地规则）或 llm（大模型）")


class DateJobMatchInput(BaseModel):
    received_date: str = Field(description="简历收到日期，格式 YYYY-MM-DD")
    job_id: str = Field(description="岗位唯一 ID")
    export_passed: bool = Field(default=True, description="是否导出通过初筛的 JSON/CSV")
    scoring_mode: str = Field(default="rules", description="软评分模式：rules（本地规则）或 llm（大模型）")
