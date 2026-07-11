from __future__ import annotations

import argparse
import json
import os

os.environ.setdefault("TRANSFORMERS_NO_ADVISORY_WARNINGS", "1")
os.environ.setdefault("USE_TORCH", "0")

from .chains import build_date_screening_chain, build_resume_review_chain


def main() -> None:
    parser = argparse.ArgumentParser(description="LangChain 简历筛查结构 demo")
    subparsers = parser.add_subparsers(dest="command", required=True)

    batch = subparsers.add_parser("batch", help="按日期批量筛查")
    batch.add_argument("--date", required=True)
    batch.add_argument("--job-id", required=True)
    batch.add_argument("--no-export", action="store_true")

    review = subparsers.add_parser("review", help="单份简历复核")
    review.add_argument("--resume-id", required=True)
    review.add_argument("--job-id", required=True)

    args = parser.parse_args()
    if args.command == "batch":
        result = build_date_screening_chain().invoke(
            {
                "received_date": args.date,
                "job_id": args.job_id,
                "export_passed": not args.no_export,
            }
        )
    else:
        result = build_resume_review_chain().invoke(
            {
                "resume_id": args.resume_id,
                "job_id": args.job_id,
            }
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
