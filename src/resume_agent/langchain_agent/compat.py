from __future__ import annotations

from typing import Any


class LangChain1AgentAdapter:
    """Expose the legacy AgentExecutor invoke/result shape for a 1.x agent graph."""

    def __init__(self, graph: Any) -> None:
        self._graph = graph

    def invoke(self, inputs: dict[str, Any]) -> dict[str, Any]:
        user_input = inputs.get("input") or inputs.get("file_path") or ""
        result = self._graph.invoke(
            {"messages": [{"role": "user", "content": str(user_input)}]}
        )
        messages = result.get("messages", []) if isinstance(result, dict) else []
        output = messages[-1].content if messages else result
        return {"output": output}


def create_compatible_agent(
    llm: Any,
    tools: list[Any],
    system_prompt: str,
    legacy_prompt: Any,
) -> Any:
    """Create an agent on LangChain 1.x or its pre-1.0 API."""

    try:
        from langchain.agents import create_agent

        return LangChain1AgentAdapter(
            create_agent(model=llm, tools=tools, system_prompt=system_prompt)
        )
    except ImportError:
        from langchain.agents import AgentExecutor

        try:
            from langchain.agents import create_tool_calling_agent

            agent = create_tool_calling_agent(llm, tools, legacy_prompt)
        except ImportError:
            from langchain.agents import create_openai_tools_agent

            agent = create_openai_tools_agent(llm, tools, legacy_prompt)
        return AgentExecutor(agent=agent, tools=tools, verbose=True)
