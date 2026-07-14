from __future__ import annotations

import importlib


def test_all_application_adapters_import() -> None:
    """Catch missing dependencies and import-time errors across advertised adapters."""
    modules = [
        "src.resume_agent.cli",
        "src.resume_agent.mcp_server",
        "src.resume_agent.mcp_tools",
        "src.resume_agent.vision_extractor",
        "src.resume_agent.langchain_agent.agent",
        "src.resume_agent.langchain_agent.chains",
        "src.resume_agent.langchain_agent.compat",
        "src.resume_agent.langchain_agent.document_agent",
        "src.resume_agent.langchain_agent.resume_analysis_agent",
        "src.resume_agent.langchain_agent.schemas",
        "src.resume_agent.langchain_agent.tools",
    ]
    for module in modules:
        assert importlib.import_module(module)
