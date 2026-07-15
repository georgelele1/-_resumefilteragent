from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from src.resume_agent import mcp_tools

from .schemas import (
    DateJobMatchInput,
    JobLookupInput,
    JobUpdateInput,
    ResumeJobMatchInput,
    ResumeLookupInput,
    ResumeMetadataQuery,
)


class DocumentPathInput(BaseModel):
    file_path: str = Field(description="当前项目目录内的简历文件绝对路径")


def build_document_extraction_tools() -> list[StructuredTool]:
    """Adapters for the same extraction functions exposed by the MCP server."""
    specs = [
        ("inspect_resume_document", "先检查格式、文本质量及可用工具。", mcp_tools.inspect_resume_document),
        ("extract_document_with_pdfplumber", "提取文本型 PDF 的版面结构。", mcp_tools.extract_document_with_pdfplumber),
        ("extract_document_with_pandoc", "通过 Pandoc AST 提取 DOCX 结构。", mcp_tools.extract_document_with_pandoc),
        ("extract_document_with_vision", "对扫描 PDF 或图片执行视觉 OCR，成本较高。", mcp_tools.extract_document_with_vision),
    ]
    return [
        StructuredTool.from_function(
            name=name,
            description=description,
            func=func,
            args_schema=DocumentPathInput,
            return_direct=name != "inspect_resume_document",
        )
        for name, description, func in specs
    ]


def build_resume_tools() -> list[StructuredTool]:
    return [
        StructuredTool.from_function(
            name="list_resume_dates",
            description="列出简历数据库中已有的收到日期。优先调用它来确认批量筛查日期。",
            func=_list_resume_dates,
        ),
        StructuredTool.from_function(
            name="fetch_resume_metadata",
            description="按收到日期和领域抓取简历 metadata，不返回 raw_text，适合先做候选人列表检索。",
            func=_fetch_resume_metadata,
            args_schema=ResumeMetadataQuery,
        ),
        StructuredTool.from_function(
            name="get_resume_json",
            description="按 resume_id 获取单份简历完整结构化 JSON。只有需要深度复核时再调用。",
            func=_get_resume_json,
            args_schema=ResumeLookupInput,
        ),
        StructuredTool.from_function(
            name="get_resume_source_text",
            description="读取候选人的本地原始简历文件并返回临时全文；人工分析时优先使用它。",
            func=_get_resume_source_text,
            args_schema=ResumeLookupInput,
        ),
        StructuredTool.from_function(
            name="fetch_jobs",
            description="列出岗位数据库中的所有岗位。",
            func=_fetch_jobs,
        ),
        StructuredTool.from_function(
            name="get_job_json",
            description="按 job_id 获取岗位硬约束和软评分配置。",
            func=_get_job_json,
            args_schema=JobLookupInput,
        ),
        StructuredTool.from_function(
            name="get_job_analysis_template",
            description="按 job_id 获取岗位描述、职责、分层技能需求和复核分析模板。",
            func=_get_job_analysis_template,
            args_schema=JobLookupInput,
        ),
        StructuredTool.from_function(
            name="update_job",
            description="新增或更新岗位 JSON。适合根据用户要求调整已有职位的技能、职责和分析模板。",
            func=_update_job,
            args_schema=JobUpdateInput,
        ),
        StructuredTool.from_function(
            name="evaluate_resume_constraints",
            description="对单份简历和岗位先执行硬约束，再在通过后返回软评分明细。",
            func=_evaluate_resume_constraints,
            args_schema=ResumeJobMatchInput,
        ),
        StructuredTool.from_function(
            name="match_resume_to_job",
            description="对单份简历和岗位执行匹配；可选择 rules 或 llm 软评分，硬约束始终在本地先执行。",
            func=_match_resume_to_job,
            args_schema=ResumeJobMatchInput,
        ),
        StructuredTool.from_function(
            name="match_date_to_job",
            description="按日期批量匹配岗位；可选择 rules 或 llm 软评分，LLM 只处理本地硬约束通过者。",
            func=_match_date_to_job,
            args_schema=DateJobMatchInput,
        ),
        StructuredTool.from_function(
            name="list_exports",
            description="列出已导出的初筛通过批次。",
            func=_list_exports,
        ),
    ]


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _list_resume_dates() -> str:
    return _json(mcp_tools.list_resume_dates())


def _fetch_resume_metadata(received_date: str | None = None, domain: str | None = None) -> str:
    return _json(mcp_tools.fetch_resume_metadata(received_date=received_date, domain=domain))


def _get_resume_json(resume_id: str) -> str:
    return _json(mcp_tools.get_resume_json(resume_id))


def _get_resume_source_text(resume_id: str) -> str:
    return _json(mcp_tools.get_resume_source_text(resume_id))


def _fetch_jobs() -> str:
    return _json(mcp_tools.fetch_jobs())


def _get_job_json(job_id: str) -> str:
    return _json(mcp_tools.get_job_json(job_id))


def _get_job_analysis_template(job_id: str) -> str:
    return _json(mcp_tools.get_job_analysis_template(job_id))


def _update_job(job: dict) -> str:
    return _json(mcp_tools.update_job(job))


def _evaluate_resume_constraints(resume_id: str, job_id: str) -> str:
    return _json(mcp_tools.evaluate_resume_constraints(resume_id, job_id))


def _match_resume_to_job(resume_id: str, job_id: str, scoring_mode: str = "rules") -> str:
    return _json(mcp_tools.match_resume_to_job(resume_id, job_id, scoring_mode=scoring_mode))


def _match_date_to_job(
    received_date: str, job_id: str, export_passed: bool = True, scoring_mode: str = "rules"
) -> str:
    return _json(
        mcp_tools.match_date_to_job(
            received_date, job_id, export_passed=export_passed, scoring_mode=scoring_mode
        )
    )


def _list_exports() -> str:
    return _json(mcp_tools.list_exports())
