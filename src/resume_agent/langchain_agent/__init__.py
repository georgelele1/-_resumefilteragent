"""LangChain orchestration layer for the resume screening agent."""

__all__ = [
    "build_date_screening_chain",
    "build_resume_review_chain",
    "build_resume_tools",
    "create_resume_screening_agent",
    "create_document_extraction_agent",
]


def __getattr__(name: str):
    if name == "create_resume_screening_agent":
        from .agent import create_resume_screening_agent

        return create_resume_screening_agent
    if name == "create_document_extraction_agent":
        from .document_agent import create_document_extraction_agent

        return create_document_extraction_agent
    if name in {"build_date_screening_chain", "build_resume_review_chain"}:
        from .chains import build_date_screening_chain, build_resume_review_chain

        return {
            "build_date_screening_chain": build_date_screening_chain,
            "build_resume_review_chain": build_resume_review_chain,
        }[name]
    if name == "build_resume_tools":
        from .tools import build_resume_tools

        return build_resume_tools
    raise AttributeError(name)
