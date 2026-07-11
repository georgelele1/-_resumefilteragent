from __future__ import annotations

from datetime import date, datetime

from .models import JobRequirement, MatchResult, ResumeProfile
from .parser import EDUCATION_ORDER


PASS_SCORE = 70.0
DEFAULT_SOFT_WEIGHTS = {
    "required_skills": 50,
    "preferred_skills": 20,
    "keywords": 20,
    "domain": 10,
}


def match_resume(profile: ResumeProfile, resume_path: str, job: JobRequirement) -> MatchResult:
    hard_passed, hard_reasons = evaluate_hard_constraints(profile, job)
    if not hard_passed:
        return MatchResult(
            resume_id=profile.metadata.resume_id,
            candidate_name=profile.metadata.candidate_name,
            job_id=job.job_id,
            job_title=job.title,
            score=0.0,
            passed=False,
            hard_constraints_passed=False,
            hard_constraint_reasons=hard_reasons,
            soft_score_reasons=[],
            reasons=hard_reasons + ["硬约束未通过，未进入软约束评分。"],
            resume_json_path=resume_path,
        )

    score, soft_reasons = evaluate_soft_score(profile, job)
    score = round(min(score, 100.0), 1)
    return MatchResult(
        resume_id=profile.metadata.resume_id,
        candidate_name=profile.metadata.candidate_name,
        job_id=job.job_id,
        job_title=job.title,
        score=score,
        passed=score >= PASS_SCORE,
        hard_constraints_passed=True,
        hard_constraint_reasons=hard_reasons,
        soft_score_reasons=soft_reasons,
        reasons=hard_reasons + soft_reasons,
        resume_json_path=resume_path,
    )


def evaluate_hard_constraints(profile: ResumeProfile, job: JobRequirement) -> tuple[bool, list[str]]:
    passed = True
    reasons: list[str] = []

    if _education_ok(profile.education_level, job.min_education):
        reasons.append(f"硬约束通过: 学历满足最低要求 {job.min_education}")
    else:
        passed = False
        reasons.append(f"硬约束失败: 学历需要{job.min_education}, 当前{profile.education_level or '未知'}")

    if profile.work_years >= job.min_work_years:
        reasons.append(f"硬约束通过: 工作年限 {profile.work_years:g}年 >= {job.min_work_years:g}年")
    else:
        passed = False
        reasons.append(f"硬约束失败: 工作年限需要{job.min_work_years:g}年, 当前{profile.work_years:g}年")

    age = _age_on_received_date(profile)
    if job.min_age is not None:
        if age is not None and age >= job.min_age:
            reasons.append(f"硬约束通过: 年龄 {age}岁 >= {job.min_age}岁")
        else:
            passed = False
            reasons.append(f"硬约束失败: 年龄需要不低于{job.min_age}岁, 当前{age if age is not None else '未知'}")

    if job.max_age is not None:
        if age is not None and age <= job.max_age:
            reasons.append(f"硬约束通过: 年龄 {age}岁 <= {job.max_age}岁")
        else:
            passed = False
            reasons.append(f"硬约束失败: 年龄需要不高于{job.max_age}岁, 当前{age if age is not None else '未知'}")

    return passed, reasons


def evaluate_soft_score(profile: ResumeProfile, job: JobRequirement) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    weights = _soft_weights(job)

    resume_skills = {skill.lower() for skill in profile.skills}
    required = {skill.lower() for skill in job.required_skills}
    preferred = {skill.lower() for skill in job.preferred_skills}

    required_hits = required & resume_skills
    if required:
        score += weights["required_skills"] * len(required_hits) / len(required)
    reasons.append(f"软评分: 必备能力/技能命中 {len(required_hits)}/{len(required)}")

    preferred_hits = preferred & resume_skills
    if preferred:
        score += weights["preferred_skills"] * len(preferred_hits) / len(preferred)
    reasons.append(f"软评分: 加分能力/技能命中 {len(preferred_hits)}/{len(preferred)}")

    keyword_hits = [keyword for keyword in job.keywords if keyword.lower() in profile.raw_text.lower()]
    if job.keywords:
        score += weights["keywords"] * len(keyword_hits) / len(job.keywords)
    reasons.append(f"软评分: 岗位关键词命中 {len(keyword_hits)}/{len(job.keywords)}")

    if profile.metadata.domain == job.domain:
        score += weights["domain"]
        reasons.append(f"软评分: 领域分类匹配 {profile.metadata.domain}")
    else:
        reasons.append(f"软评分: 领域分类不一致，简历{profile.metadata.domain}, 岗位{job.domain}")

    return score, reasons


def _education_ok(candidate: str | None, minimum: str) -> bool:
    if not candidate:
        return False
    return EDUCATION_ORDER.get(candidate, 0) >= EDUCATION_ORDER.get(minimum, 0)


def _soft_weights(job: JobRequirement) -> dict[str, float]:
    if "education" in job.weights or "work_years" in job.weights:
        return DEFAULT_SOFT_WEIGHTS

    weights = DEFAULT_SOFT_WEIGHTS | job.weights
    total = sum(weights.values())
    if not total:
        return DEFAULT_SOFT_WEIGHTS
    return {key: value * 100 / total for key, value in weights.items()}


def _age_on_received_date(profile: ResumeProfile) -> int | None:
    birth_date = _parse_date(profile.metadata.birth_date)
    received_date = _parse_date(profile.metadata.received_date)
    if not birth_date or not received_date:
        return None
    age = received_date.year - birth_date.year
    if (received_date.month, received_date.day) < (birth_date.month, birth_date.day):
        age -= 1
    return age


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y/%m/%d", "%Y/%m"):
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.date()
        except ValueError:
            continue
    return None
