from __future__ import annotations

import json
import sys
import traceback
from typing import Any, Callable

from . import mcp_tools


SERVER_INFO = {"name": "resume-screening-mcp", "version": "0.1.0"}


TOOLS: dict[str, dict[str, Any]] = {
    "inspect_resume_document": {
        "description": "检查简历文件格式、文本质量和可用提取工具；智能体应首先调用此工具。",
        "inputSchema": {
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.inspect_resume_document,
    },
    "extract_document_with_pdfplumber": {
        "description": "使用 pdfplumber 提取文本型 PDF 的文字、页码和坐标；不调用视觉模型。",
        "inputSchema": {
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.extract_document_with_pdfplumber,
    },
    "extract_document_with_pandoc": {
        "description": "使用 Pandoc AST 提取 DOCX 标题、段落、列表和表格结构。",
        "inputSchema": {
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.extract_document_with_pandoc,
    },
    "extract_document_with_vision": {
        "description": "使用 OpenAI 视觉 OCR 提取扫描 PDF 或图片简历；成本较高，仅在需要时调用。",
        "inputSchema": {
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.extract_document_with_vision,
    },
    "list_resume_dates": {
        "description": "列出简历数据库中已有的收到日期。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "handler": mcp_tools.list_resume_dates,
    },
    "fetch_resume_metadata": {
        "description": "按收到日期和领域抓取简历 metadata 列表，不返回 raw_text，节省上下文和计算。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "received_date": {"type": "string", "description": "可选，格式 YYYY-MM-DD"},
                "domain": {"type": "string", "description": "可选，例如 金融开发"},
            },
            "additionalProperties": False,
        },
        "handler": mcp_tools.fetch_resume_metadata,
    },
    "get_resume_json": {
        "description": "按 resume_id 获取单份简历结构化 JSON。",
        "inputSchema": {
            "type": "object",
            "properties": {"resume_id": {"type": "string"}},
            "required": ["resume_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.get_resume_json,
    },
    "get_resume_source_text": {
        "description": "按 resume_id 读取本地原始简历并临时提取全文，供分析智能体使用；不依赖简历结构化 JSON 字段。",
        "inputSchema": {
            "type": "object",
            "properties": {"resume_id": {"type": "string"}},
            "required": ["resume_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.get_resume_source_text,
    },
    "fetch_jobs": {
        "description": "列出岗位数据库中的岗位 JSON。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "handler": mcp_tools.fetch_jobs,
    },
    "get_job_json": {
        "description": "按 job_id 获取岗位约束 JSON。",
        "inputSchema": {
            "type": "object",
            "properties": {"job_id": {"type": "string"}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.get_job_json,
    },
    "get_job_analysis_template": {
        "description": "按 job_id 获取岗位描述、职责、技能需求和后期复核分析模板。",
        "inputSchema": {
            "type": "object",
            "properties": {"job_id": {"type": "string"}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.get_job_analysis_template,
    },
    "update_job": {
        "description": "新增或更新岗位 JSON，支持岗位描述、职责、技能需求和分析模板字段。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job": {
                    "type": "object",
                    "description": "完整岗位 JSON，必须包含 job_id、title、domain、min_education、min_work_years、required_skills。",
                }
            },
            "required": ["job"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.update_job,
    },
    "evaluate_resume_constraints": {
        "description": "先执行硬约束，再在通过后返回软评分明细，用于解释单份简历是否适配岗位。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "resume_id": {"type": "string"},
                "job_id": {"type": "string"},
            },
            "required": ["resume_id", "job_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.evaluate_resume_constraints,
    },
    "match_resume_to_job": {
        "description": "先执行本地硬约束，再按 rules 或 llm 模式执行软评分。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "resume_id": {"type": "string"},
                "job_id": {"type": "string"},
                "scoring_mode": {"type": "string", "enum": ["rules", "llm"], "default": "rules"},
            },
            "required": ["resume_id", "job_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.match_resume_to_job,
    },
    "match_date_to_job": {
        "description": "按日期先执行本地硬约束，再按 rules 或 llm 模式软评分并导出。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "received_date": {"type": "string"},
                "job_id": {"type": "string"},
                "export_passed": {"type": "boolean", "default": True},
                "scoring_mode": {"type": "string", "enum": ["rules", "llm"], "default": "rules"},
            },
            "required": ["received_date", "job_id"],
            "additionalProperties": False,
        },
        "handler": mcp_tools.match_date_to_job,
    },
    "list_exports": {
        "description": "列出已导出的初筛通过批次。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "handler": mcp_tools.list_exports,
    },
}


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        request = json.loads(line)
        response = handle_request(request)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def handle_request(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method")
    request_id = request.get("id")

    try:
        if method == "initialize":
            return _result(
                request_id,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return _result(
                request_id,
                {
                    "tools": [
                        {
                            "name": name,
                            "description": spec["description"],
                            "inputSchema": spec["inputSchema"],
                        }
                        for name, spec in TOOLS.items()
                    ]
                },
            )
        if method == "tools/call":
            params = request.get("params", {})
            name = params.get("name")
            arguments = params.get("arguments", {})
            if name not in TOOLS:
                raise ValueError(f"未知工具: {name}")
            handler: Callable[..., Any] = TOOLS[name]["handler"]
            payload = handler(**arguments)
            return _result(
                request_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )
        raise ValueError(f"不支持的方法: {method}")
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {
                "code": -32000,
                "message": str(exc),
                "data": traceback.format_exc(),
            },
        }


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


if __name__ == "__main__":
    main()
