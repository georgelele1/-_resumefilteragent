from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.resume_agent.extractor import extract_document
from src.resume_agent.parser import parse_resume_document


FIELDS = ("candidate_name", "birth_date", "domain", "education_level", "graduation_year", "work_years", "skills")


def estimated_tokens(path: Path) -> int:
    if path.suffix.lower() in {".txt", ".md"}:
        return max(1, len(path.read_text(encoding="utf-8", errors="ignore")) // 2)
    return max(1, path.stat().st_size // 750)


def value(payload: dict[str, Any], field: str) -> Any:
    if field in {"candidate_name", "birth_date", "domain"}:
        return payload.get("metadata", {}).get(field)
    result = payload.get(field)
    return sorted(result) if field == "skills" and isinstance(result, list) else result


def run_case(case: dict[str, Any], mode: str) -> dict[str, Any]:
    source = ROOT / case["source"]
    golden = json.loads((ROOT / case["golden"]).read_text(encoding="utf-8"))
    started = time.perf_counter()
    document = extract_document(source, vision_mode=mode)
    profile = asdict(parse_resume_document(document, source, case["received_date"]))
    checks = {field: value(profile, field) == value(golden, field) for field in FIELDS}
    usage = document.token_usage
    return {
        "id": case["id"],
        "passed": all(checks.values()),
        "checks": checks,
        "extraction_method": document.extraction_method,
        "warnings": document.warnings,
        "estimated_tokens": estimated_tokens(source),
        "actual_tokens": int(usage.get("total_tokens", 0)),
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="简历解析/OCR 回归验证 harness")
    parser.add_argument("--cases", type=Path, default=ROOT / "evals" / "cases.json")
    parser.add_argument("--mode", choices=["off", "auto", "always"], default="off")
    parser.add_argument("--max-total-tokens", type=int, default=3000)
    parser.add_argument("--max-case-tokens", type=int, default=1200)
    parser.add_argument("--report", type=Path, default=ROOT / "evals" / "reports" / "latest.json")
    args = parser.parse_args()
    if args.max_total_tokens < 1 or args.max_case_tokens < 1:
        parser.error("token 限制必须是正整数")

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    spent = 0
    for case in cases:
        estimate = estimated_tokens(ROOT / case["source"])
        if estimate > args.max_case_tokens:
            results.append({"id": case["id"], "passed": False, "skipped": "超过单案例 token 预算", "estimated_tokens": estimate})
            continue
        if spent + estimate > args.max_total_tokens:
            results.append({"id": case["id"], "passed": False, "skipped": "超过整批 token 预算", "estimated_tokens": estimate})
            break
        result = run_case(case, args.mode)
        charged = result["actual_tokens"] or result["estimated_tokens"]
        spent += charged
        result["charged_tokens"] = charged
        if charged > args.max_case_tokens:
            result["passed"] = False
            result["budget_violation"] = "实际 token 消耗超过单案例预算"
        results.append(result)
        if spent > args.max_total_tokens:
            result["passed"] = False
            result["budget_violation"] = "实际 token 消耗超过整批预算"
            break

    report = {
        "mode": args.mode,
        "max_total_tokens": args.max_total_tokens,
        "max_case_tokens": args.max_case_tokens,
        "charged_tokens": spent,
        "passed": bool(results) and all(item.get("passed") for item in results),
        "results": results,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
