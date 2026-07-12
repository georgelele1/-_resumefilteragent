from __future__ import annotations

import json
import os


ANALYSIS_INSTRUCTIONS = """你是严谨的招聘复核智能体。
只允许依据用户消息中提供的“本地原始简历文本”和“岗位 JSON”进行分析，不得使用外部知识补全候选人经历。
必须优先读取岗位 JSON 中的 description、responsibilities、skill_requirements、analysis_template 字段。
如果岗位 JSON 提供了 analysis_template.sections，请严格按这些章节组织输出。
如果岗位 JSON 提供了 analysis_template.evidence_rules，请逐条执行证据规则。
请用中文输出以下部分：
1. 核心匹配结论；
2. 与岗位要求对应的优势及原文证据；
3. 风险、缺失证据和可能的筛选偏差；
4. 建议追问的问题；
5. 最终建议：推荐面试、进入储备或不推荐。
若原文没有某项信息，必须明确写“原文未提供”，不得猜测。"""


def analyze_resume(resume_id: str, job_id: str) -> str:
    """Review local source text against a job without legacy LangChain agents."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("分析智能体需要设置 OPENAI_API_KEY。")

    from openai import OpenAI

    from src.resume_agent.mcp_tools import get_job_json, get_resume_source_text

    source = get_resume_source_text(resume_id)
    job = get_job_json(job_id)
    template = _job_analysis_template(job["job"])
    model = os.getenv("ANALYSIS_MODEL", os.getenv("OPENAI_MODEL", "gpt-5.4-mini"))
    response = OpenAI(api_key=api_key).responses.create(
        model=model,
        instructions=ANALYSIS_INSTRUCTIONS,
        input=(
            f"候选人简历 ID：{resume_id}\n"
            f"原始文件：{source['source_file']}\n"
            f"文本提取方式：{source['extraction_method']}\n\n"
            "=== 本地原始简历文本 ===\n"
            f"{source['text']}\n\n"
            "=== 岗位 JSON ===\n"
            f"{json.dumps(job['job'], ensure_ascii=False, indent=2)}\n\n"
            "=== 岗位分析模板 ===\n"
            f"{template}"
        ),
    )
    if not response.output_text:
        raise RuntimeError("分析模型未返回文本结果。")
    return response.output_text


def _job_analysis_template(job: dict) -> str:
    template = job.get("analysis_template") or {}
    sections = template.get("sections") or [
        "硬约束核验",
        "核心技能匹配",
        "项目/经历证据",
        "风险与缺口",
        "面试追问",
        "最终建议",
    ]
    evidence_rules = template.get("evidence_rules") or [
        "每个优势必须引用简历原文证据。",
        "只在技能列表出现、项目经历没有使用场景时，标记为弱证据。",
        "缺失项必须写明原文未提供。",
    ]
    scoring_focus = template.get("scoring_focus") or []
    return json.dumps(
        {
            "sections": sections,
            "evidence_rules": evidence_rules,
            "scoring_focus": scoring_focus,
            "responsibilities": job.get("responsibilities", []),
            "skill_requirements": job.get("skill_requirements", {}),
        },
        ensure_ascii=False,
        indent=2,
    )
