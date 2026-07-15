from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableLambda

from src.resume_agent import mcp_tools


def build_date_screening_chain() -> RunnableLambda:
    """Build a deterministic chain for date-level batch screening."""

    def _run(payload: dict[str, Any]) -> dict[str, Any]:
        received_date = payload["received_date"]
        job_id = payload["job_id"]
        export_passed = payload.get("export_passed", True)
        scoring_mode = payload.get("scoring_mode", "rules")
        return mcp_tools.match_date_to_job(
            received_date, job_id, export_passed=export_passed, scoring_mode=scoring_mode
        )

    return RunnableLambda(_run)


def build_resume_review_chain() -> RunnableLambda:
    """Build a deterministic chain for one resume and one job."""

    def _run(payload: dict[str, Any]) -> dict[str, Any]:
        resume_id = payload["resume_id"]
        job_id = payload["job_id"]
        scoring_mode = payload.get("scoring_mode", "rules")
        metadata = mcp_tools.get_resume_json(resume_id)
        job = mcp_tools.get_job_json(job_id)
        evaluation = mcp_tools.evaluate_resume_constraints(resume_id, job_id)
        match = mcp_tools.match_resume_to_job(resume_id, job_id, scoring_mode=scoring_mode)
        return {
            "resume": metadata,
            "job": job,
            "evaluation": evaluation,
            "match": match["match"],
        }

    return RunnableLambda(_run)
