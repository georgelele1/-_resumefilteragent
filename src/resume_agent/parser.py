from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .models import ResumeMetadata, ResumeProfile
from .extractor import ExtractedDocument


EDUCATION_ORDER = {
    "高中": 1,
    "大专": 2,
    "本科": 3,
    "硕士": 4,
    "博士": 5,
}

DOMAIN_KEYWORDS = {
    "金融开发": ["金融", "风控", "量化", "交易", "支付", "银行", "证券"],
    "后端开发": ["后端", "Java", "Python", "Go", "微服务", "Spring", "Django", "API"],
    "前端开发": ["前端", "React", "Vue", "TypeScript", "JavaScript", "小程序"],
    "数据分析": ["数据分析", "SQL", "BI", "指标", "报表", "Tableau", "PowerBI"],
    "算法工程": ["算法", "机器学习", "深度学习", "NLP", "推荐", "OCR", "LLM"],
}

SKILL_WORDS = [
    "Python",
    "Java",
    "Go",
    "SQL",
    "React",
    "Vue",
    "TypeScript",
    "JavaScript",
    "Spring",
    "Django",
    "FastAPI",
    "Docker",
    "Kubernetes",
    "Redis",
    "MySQL",
    "PostgreSQL",
    "MongoDB",
    "风控",
    "量化",
    "OCR",
    "NLP",
    "LLM",
]


def parse_resume_text(text: str, source_file: Path, received_date: str) -> ResumeProfile:
    normalized = _normalize(text)
    candidate_name = _extract_name(normalized)
    phone = extract_phone(normalized)
    email = extract_email(normalized)
    birth_date = _extract_birth_date(normalized)
    age = extract_age(normalized)
    education_level = _extract_education(normalized)
    graduation_year = _extract_graduation_year(normalized)
    work_years = _extract_work_years(normalized)
    skills = _extract_skills(normalized)
    domain = classify_domain(normalized)
    resume_id = _make_resume_id(candidate_name, received_date, normalized)

    metadata = ResumeMetadata(
        resume_id=resume_id,
        candidate_name=candidate_name,
        birth_date=birth_date,
        received_date=received_date,
        domain=domain,
        source_file=str(source_file),
        phone=phone,
        email=email,
    )
    return ResumeProfile(
        metadata=metadata,
        education_level=education_level,
        graduation_year=graduation_year,
        age=age,
        work_years=work_years,
        skills=skills,
        experiences=_extract_experiences(normalized),
        raw_text=normalized,
    )


def parse_resume_document(document: ExtractedDocument, source_file: Path, received_date: str) -> ResumeProfile:
    """Parse semantic fields while retaining auditable source document blocks."""
    profile = parse_resume_text(document.text, source_file, received_date)
    profile.document_structure = {
        "extraction_method": document.extraction_method,
        "warnings": document.warnings,
        "token_usage": document.token_usage,
        "blocks": [
            {
                "id": block.id,
                "type": block.type,
                "text": block.text,
                "level": block.level,
                "page": block.page,
                "style": block.style,
                "bbox": block.bbox,
            }
            for block in document.blocks
        ],
    }
    return profile


def classify_domain(text: str) -> str:
    scores = {
        domain: sum(1 for keyword in keywords if keyword.lower() in text.lower())
        for domain, keywords in DOMAIN_KEYWORDS.items()
    }
    best_domain, best_score = max(scores.items(), key=lambda item: item[1])
    return best_domain if best_score > 0 else "未分类"


def _normalize(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text.strip())


def extract_name(text: str) -> str:
    match = re.search(r"(?:姓名|Name)[:：]\s*([\u4e00-\u9fa5A-Za-z ]{2,30})", text, re.I)
    if match:
        return _compact_chinese_name(match.group(1).strip())
    contact_name = _extract_name_near_contact(text)
    if contact_name:
        return contact_name
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return first_line[:20] if first_line else "未知候选人"


def _extract_name(text: str) -> str:
    return extract_name(text)


def _extract_name_near_contact(text: str) -> str | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    contact_markers = ("年龄", "电话", "手机", "邮箱", "Email", "E-mail", "户籍")
    for index, line in enumerate(lines):
        if not any(marker.lower() in line.lower() for marker in contact_markers):
            continue
        for candidate in reversed(lines[max(0, index - 3) : index]):
            name = _candidate_name_from_line(candidate)
            if name:
                return name
    return None


def _candidate_name_from_line(line: str) -> str | None:
    compact = _compact_chinese_name(line)
    if not re.fullmatch(r"[\u4e00-\u9fa5]{2,4}", compact):
        return None
    blocked = {"项目经历", "教育背景", "工作经历", "实习经历", "相关技能", "自我评价"}
    return None if compact in blocked else compact


def _compact_chinese_name(value: str) -> str:
    if re.fullmatch(r"[\u4e00-\u9fa5](?:\s+[\u4e00-\u9fa5]){1,3}", value.strip()):
        return re.sub(r"\s+", "", value.strip())
    return value.strip()


def _extract_birth_date(text: str) -> str | None:
    match = re.search(r"(?:出生|生日|出生年月|Birth)[:：]?\s*(\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?)", text, re.I)
    return match.group(1).replace("年", "-").replace("月", "-").replace("日", "") if match else None


def extract_age(text: str) -> int | None:
    match = re.search(r"(?:年龄|Age)[:：]?\s*(\d{1,2})(?:\s*岁)?", text, re.I)
    if not match:
        return None
    age = int(match.group(1))
    return age if 16 <= age <= 80 else None


def extract_phone(text: str) -> str | None:
    """Extract and normalize a mainland mobile or explicitly labelled phone number."""
    mobile = re.search(r"(?<!\d)(?:\+?86[\s-]?)?(1[3-9]\d(?:[\s-]?\d){8})(?!\d)", text)
    if mobile:
        return re.sub(r"\D", "", mobile.group(1))

    labelled = re.search(
        r"(?:联系电话|联系方式|电话|手机|Phone|Mobile|Tel)\s*[:：]?\s*([+\d(][\d\s()\-]{6,20}\d)",
        text,
        re.I,
    )
    if not labelled:
        return None
    digits = re.sub(r"\D", "", labelled.group(1))
    if digits.startswith("86") and len(digits) == 13:
        digits = digits[2:]
    return digits if 7 <= len(digits) <= 12 else None


def extract_email(text: str) -> str | None:
    match = re.search(r"(?<![\w.+-])([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})(?![\w.-])", text, re.I)
    return match.group(1).lower() if match else None


def _extract_education(text: str) -> str | None:
    found = [level for level in EDUCATION_ORDER if level in text]
    return max(found, key=lambda level: EDUCATION_ORDER[level]) if found else None


def _extract_graduation_year(text: str) -> int | None:
    match = re.search(r"(?:毕业|Graduation)[:：]?\s*(20\d{2}|19\d{2})", text, re.I)
    return int(match.group(1)) if match else None


def _extract_work_years(text: str) -> float:
    match = re.search(r"(\d+(?:\.\d+)?)\s*年(?:以上)?[\u4e00-\u9fa5A-Za-z]{0,12}?(?:工作|开发|相关|项目)?经验", text)
    if match:
        return float(match.group(1))
    dated_ranges = re.findall(r"(20\d{2}|19\d{2})\s*[-~至到]\s*(20\d{2}|19\d{2}|至今|现在)", text)
    if dated_ranges:
        spans = []
        for start, end in dated_ranges:
            end_year = 2026 if end in {"至今", "现在"} else int(end)
            spans.append(max(0, end_year - int(start)))
        return float(sum(spans))

    work_section = "\n".join(
        line for line in text.splitlines() if any(word in line for word in ["工作经历", "项目经历", "任职", "公司"])
    )
    years = [int(year) for year in re.findall(r"(20\d{2}|19\d{2})", work_section)]
    if len(years) >= 2:
        return max(0, max(years) - min(years))
    return 0


def _extract_skills(text: str) -> list[str]:
    lower_text = text.lower()
    return sorted({skill for skill in SKILL_WORDS if skill.lower() in lower_text})


def _extract_experiences(text: str) -> list[dict[str, str]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    experience_lines = [line for line in lines if any(word in line for word in ["公司", "项目", "负责", "开发"])]
    return [{"summary": line} for line in experience_lines[:10]]


def _make_resume_id(candidate_name: str, received_date: str, text: str) -> str:
    digest = hashlib.sha1(f"{candidate_name}|{received_date}|{text[:500]}".encode("utf-8")).hexdigest()[:10]
    return f"RES-{received_date.replace('-', '')}-{digest}"
