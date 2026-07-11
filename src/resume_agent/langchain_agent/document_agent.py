from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from .tools import build_document_extraction_tools


SYSTEM_PROMPT = """你是简历文档提取路由智能体，可调用一组与 MCP server 同源的工具。
必须先调用 inspect_resume_document。DOCX 使用 Pandoc；文本型 PDF 使用 pdfplumber；扫描 PDF、图片或
vision_recommended=true 时使用视觉 OCR。不要重复调用完整提取工具，除非首次调用明确失败。
最终直接返回提取工具的 JSON，不改写简历内容。"""


def create_document_extraction_agent(llm: BaseChatModel) -> Any:
    tools = build_document_extraction_tools()
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            ("human", "请选择合适的 MCP 文档工具提取此简历：{file_path}"),
            MessagesPlaceholder("agent_scratchpad"),
        ]
    )
    try:
        from langchain.agents import AgentExecutor, create_tool_calling_agent

        agent = create_tool_calling_agent(llm, tools, prompt)
    except ImportError:
        from langchain.agents import AgentExecutor, create_openai_tools_agent

        agent = create_openai_tools_agent(llm, tools, prompt)
    return AgentExecutor(agent=agent, tools=tools, verbose=True)


def extract_document_with_agent(path: Path) -> Any:
    """Let a tool-calling model select one MCP-backed extraction tool."""
    from langchain_openai import ChatOpenAI

    from src.resume_agent.extractor import DocumentBlock, ExtractedDocument

    model = os.getenv("DOCUMENT_ROUTER_MODEL", "gpt-5.4-mini")
    result = create_document_extraction_agent(ChatOpenAI(model=model)).invoke({"file_path": str(path.resolve())})
    payload = result.get("output", result)
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, dict) or "blocks" not in payload:
        raise RuntimeError("文档路由智能体未返回 MCP 提取工具结果。")
    return ExtractedDocument(
        text=payload.get("text", ""),
        blocks=[DocumentBlock(**block) for block in payload["blocks"]],
        extraction_method=f"agent->{payload.get('extraction_method', 'unknown')}",
        warnings=payload.get("warnings", []),
    )
