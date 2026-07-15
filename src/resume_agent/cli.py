from __future__ import annotations

import argparse
from pathlib import Path

from .extractor import extract_document
from .mcp_tools import match_date_to_job
from .models import JobRequirement
from .parser import parse_resume_document
from .storage import (
    archive_raw_resume,
    attach_source_provenance,
    save_job,
    save_resume,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="简历筛查智能体原型")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser("ingest", help="导入并解析简历")
    ingest_parser.add_argument("file", type=Path)
    ingest_parser.add_argument("--received-date", required=True, help="收到日期，格式 YYYY-MM-DD")

    match_parser = subparsers.add_parser("match", help="按日期批量匹配岗位")
    match_parser.add_argument("--date", required=True, help="收到日期，格式 YYYY-MM-DD")
    match_parser.add_argument("--job-id", required=True)
    match_parser.add_argument(
        "--scoring-mode",
        choices=["rules", "llm"],
        default="rules",
        help="软评分路径；两种模式都先执行本地硬约束",
    )

    subparsers.add_parser("init-samples", help="生成示例岗位和示例简历")

    args = parser.parse_args()
    if args.command == "ingest":
        ingest(args.file, args.received_date)
    elif args.command == "match":
        match(args.date, args.job_id, args.scoring_mode)
    elif args.command == "init-samples":
        init_samples()


def ingest(file: Path, received_date: str) -> None:
    document = extract_document(file)
    profile = parse_resume_document(document, file, received_date)
    raw_path = archive_raw_resume(file, profile.metadata.resume_id, received_date)
    attach_source_provenance(profile, file, raw_path, document.extraction_method)
    parsed_path = save_resume(profile)
    print(f"已入库: {parsed_path}")
    print(f"简历ID: {profile.metadata.resume_id}")
    print(f"领域分类: {profile.metadata.domain}")


def match(received_date: str, job_id: str, scoring_mode: str = "rules") -> None:
    payload = match_date_to_job(received_date, job_id, export_passed=True, scoring_mode=scoring_mode)
    print(f"匹配简历数: {payload['total']}")
    print(f"通过简历数: {payload['passed_count']}")
    print(f"软评分模式: {payload['scoring_mode']}")
    print(f"JSON导出: {payload['export_json_path']}")
    print(f"CSV导出: {payload['export_csv_path']}")


def init_samples() -> None:
    job = JobRequirement(
        job_id="fintech_backend_engineer",
        title="金融后端开发工程师",
        domain="金融开发",
        min_education="本科",
        min_work_years=3,
        required_skills=["Python", "SQL", "Redis"],
        max_age=35,
        preferred_skills=["Docker", "FastAPI", "风控"],
        keywords=["金融", "支付", "风控", "接口", "高并发"],
        weights={
            "required_skills": 50,
            "preferred_skills": 20,
            "keywords": 20,
            "domain": 10,
        },
    )
    job_path = save_job(job)

    sample_dir = Path("samples")
    sample_dir.mkdir(exist_ok=True)
    resume_path = sample_dir / "resume_zhang_san.txt"
    resume_path.write_text(
        "\n".join(
            [
                "姓名: 张三",
                "出生年月: 1996-03-12",
                "学历: 本科",
                "毕业: 2018",
                "5年后端开发经验",
                "技能: Python, SQL, Redis, Docker, FastAPI",
                "曾在金融科技公司负责支付接口、风控策略服务和高并发交易系统开发。",
            ]
        ),
        encoding="utf-8",
    )
    print(f"示例岗位: {job_path}")
    print(f"示例简历: {resume_path}")


if __name__ == "__main__":
    main()
