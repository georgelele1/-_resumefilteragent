from __future__ import annotations

import os
from typing import Any

os.environ.setdefault("TRANSFORMERS_NO_ADVISORY_WARNINGS", "1")
os.environ.setdefault("USE_TORCH", "0")

from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from .tools import build_resume_tools


SYSTEM_PROMPT = """你是一个 HR 简历初筛智能体。

工作规则：
1. 优先调用工具读取已有 JSON 数据库，不要要求用户重复粘贴简历全文。
2. 批量筛查时先确认收到日期和岗位 ID，再调用 match_date_to_job。
3. 单份复核时先查 metadata，再调用 evaluate_resume_constraints 或 match_resume_to_job。
4. 解释结果时必须区分硬约束和软评分。
5. 硬约束通过者进入候选池，再按总分从高到低排序并按招聘人数返回 Top N，不设置固定分数线。
"""


def create_resume_screening_agent(llm: BaseChatModel) -> Any:
    """Create a LangChain tool-calling agent executor.

    This function requires a configured chat model. The deterministic chains in
    chains.py can be used without any LLM.
    """

    tools = build_resume_tools()
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            ("human", "{input}"),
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
