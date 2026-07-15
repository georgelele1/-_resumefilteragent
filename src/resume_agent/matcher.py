from __future__ import annotations

from datetime import date, datetime

from .models import JobRequirement, MatchResult, ResumeProfile
from .parser import EDUCATION_ORDER


DEFAULT_SOFT_WEIGHTS = {
    "required_skills": 60,
    "preferred_skills": 20,
    "keywords": 25,
    "domain": 15,
}


def match_resume(profile: ResumeProfile, resume_path: str, job: JobRequirement) -> MatchResult:
    hard_passed, hard_reasons = evaluate_hard_constraints(profile, job)
    if not hard_passed:
        return MatchResult(
            resume_id=profile.metadata.resume_id,
            candidate_name=profile.metadata.candidate_name,
            phone=profile.metadata.phone,
            email=profile.metadata.email,
            job_id=job.job_id,
            job_title=job.title,
            score=0.0,
            base_score=0.0,
            bonus_score=0.0,
            semantic_bonus_evaluated=False,
            passed=False,
            hard_constraints_passed=False,
            hard_constraint_reasons=hard_reasons,
            soft_score_reasons=[],
            reasons=hard_reasons + ["硬约束未通过，未进入软约束评分。"],
            resume_json_path=resume_path,
        )

    base_score, bonus_score, soft_reasons = evaluate_score_components(profile, job)
    score = round(base_score + bonus_score, 1)
    return MatchResult(
        resume_id=profile.metadata.resume_id,
        candidate_name=profile.metadata.candidate_name,
        phone=profile.metadata.phone,
        email=profile.metadata.email,
        job_id=job.job_id,
        job_title=job.title,
        score=score,
        base_score=round(base_score, 1),
        bonus_score=round(bonus_score, 1),
        semantic_bonus_evaluated=False,
        passed=True,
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

    age, age_source = _candidate_age(profile)
    if job.min_age is not None:
        if age is not None and age >= job.min_age:
            reasons.append(f"硬约束通过: 年龄 {age}岁（{age_source}）>= {job.min_age}岁")
        else:
            passed = False
            reasons.append(f"硬约束失败: 年龄需要不低于{job.min_age}岁, 当前{age if age is not None else '未知'}")

    if job.max_age is not None:
        if age is not None and age <= job.max_age:
            reasons.append(f"硬约束通过: 年龄 {age}岁（{age_source}）<= {job.max_age}岁")
        else:
            passed = False
            reasons.append(f"硬约束失败: 年龄需要不高于{job.max_age}岁, 当前{age if age is not None else '未知'}")

    return passed, reasons


def evaluate_soft_score(profile: ResumeProfile, job: JobRequirement) -> tuple[float, list[str]]:
    base_score, bonus_score, reasons = evaluate_score_components(profile, job)
    return base_score + bonus_score, reasons


def evaluate_score_components(profile: ResumeProfile, job: JobRequirement) -> tuple[float, float, list[str]]:
    base_score = 0.0
    bonus_score = 0.0
    reasons: list[str] = []
    base_weights, bonus_max = _score_weights(job)

    resume_skills = {skill.lower() for skill in profile.skills}
    required = {skill.lower() for skill in job.required_skills}

    required_hits = required & resume_skills
    if required:
        points = base_weights["required_skills"] * len(required_hits) / len(required)
        base_score += points
    else:
        points = base_weights["required_skills"]
        base_score += points
    reasons.append(f"基础分: 必备能力命中 {len(required_hits)}/{len(required)}，获得 {points:.1f} 分")

    reasons.append(f"加分项: 待语义智能体依据项目/工作经历评估，当前 0.0/{bonus_max:.1f} 分")

    keyword_hits = [keyword for keyword in job.keywords if keyword.lower() in profile.raw_text.lower()]
    if job.keywords:
        points = base_weights["keywords"] * len(keyword_hits) / len(job.keywords)
        base_score += points
    else:
        points = base_weights["keywords"]
        base_score += points
    reasons.append(f"基础分: 岗位关键词命中 {len(keyword_hits)}/{len(job.keywords)}，获得 {points:.1f} 分")

    if profile.metadata.domain == job.domain:
        base_score += base_weights["domain"]
        reasons.append(f"基础分: 领域匹配，获得 {base_weights['domain']:.1f} 分")
    else:
        reasons.append(f"基础分: 领域不一致，获得 0 分；简历{profile.metadata.domain}, 岗位{job.domain}")

    reasons.append(f"评分汇总: 基础分 {base_score:.1f}/100 + 加分 {bonus_score:.1f} = {base_score + bonus_score:.1f}")
    return base_score, bonus_score, reasons


def build_job_analysis_template(job: JobRequirement) -> dict[str, object]:
    template = job.analysis_template or {}
    return {
        "job_id": job.job_id,
        "title": job.title,
        "domain": job.domain,
        "description": job.description,
        "responsibilities": job.responsibilities,
        "skill_requirements": job.skill_requirements,
        "sections": template.get(
            "sections",
            ["硬约束核验", "核心技能匹配", "项目证据", "风险与缺口", "建议追问", "最终建议"],
        ),
        "evidence_rules": template.get(
            "evidence_rules",
            ["每个优势必须引用简历原文证据。", "只在技能清单出现但缺少项目场景时标记为弱证据。"],
        ),
        "scoring_focus": template.get("scoring_focus", []),
    }


def _education_ok(candidate: str | None, minimum: str) -> bool:
    if not candidate:
        return False
    return EDUCATION_ORDER.get(candidate, 0) >= EDUCATION_ORDER.get(minimum, 0)


def _score_weights(job: JobRequirement) -> tuple[dict[str, float], float]:
    if "education" in job.weights or "work_years" in job.weights:
        weights = DEFAULT_SOFT_WEIGHTS
    else:
        weights = DEFAULT_SOFT_WEIGHTS | job.weights

    base = {key: max(0.0, float(weights.get(key, 0))) for key in ("required_skills", "keywords", "domain")}
    base_total = sum(base.values())
    if not base_total:
        base = {"required_skills": 60.0, "keywords": 25.0, "domain": 15.0}
        base_total = 100.0
    normalized = {key: value * 100 / base_total for key, value in base.items()}
    bonus_max = max(0.0, float(weights.get("preferred_skills", 20)))
    return normalized, bonus_max


def _candidate_age(profile: ResumeProfile) -> tuple[int | None, str]:
    age = _age_on_received_date(profile)
    if age is not None:
        return age, "由出生日期计算"
    if profile.age is not None:
        return profile.age, "由简历年龄字段识别"
    return None, "未识别"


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
