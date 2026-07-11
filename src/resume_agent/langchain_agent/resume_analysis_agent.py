from __future__ import annotations

import os


def analyze_resume(resume_id: str, job_id: str) -> str:
    """Run an on-demand tool-calling review for one selected candidate."""
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("分析智能体需要设置 OPENAI_API_KEY。")

    from langchain_openai import ChatOpenAI

    from .agent import create_resume_screening_agent

    model = os.getenv("ANALYSIS_MODEL", os.getenv("OPENAI_MODEL", "gpt-5.4-mini"))
    agent = create_resume_screening_agent(ChatOpenAI(model=model))
    result = agent.invoke(
        {
            "input": (
                f"请深度复核简历 {resume_id} 与岗位 {job_id}。"
                "必须调用 get_resume_source_text 读取本地原始简历全文，并调用 get_job_json "
                "读取岗位要求。不得调用 get_resume_json，也不得把已有结构化简历字段当作事实来源。"
                "请直接比较原始简历文本与岗位 JSON，输出优势、风险与缺失证据、可能的筛选偏差、"
                "建议追问的问题，以及建议结论（推荐面试/储备/不推荐）。"
                "不得补充简历中不存在的事实。"
            )
        }
    )
    return str(result.get("output", result))
