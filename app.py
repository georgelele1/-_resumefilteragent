from __future__ import annotations

import json
import os
from html import escape
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from src.resume_agent.extractor import extract_document
from src.resume_agent.matcher import match_resume
from src.resume_agent.models import JobRequirement
from src.resume_agent.parser import parse_resume_document
from src.resume_agent.storage import (
    EXPORT_DIR,
    archive_raw_resume,
    attach_source_provenance,
    delete_resume,
    ensure_dirs,
    iter_resume_records,
    list_resume_domains,
    list_jobs,
    load_job,
    load_resumes_by_date,
    save_job,
    save_match_export,
    save_resume,
    purge_expired_resumes,
)
from src.resume_agent.bad_cases import CATEGORY_LABELS, list_bad_cases, save_bad_case, update_bad_case_status


UPLOAD_DIR = Path("data") / "uploads"
REVIEW_STATE_VERSION = "v3"
DOMAINS = ["金融开发", "后端开发", "前端开发", "数据分析", "算法工程", "未分类"]
EDUCATION_LEVELS = ["高中", "大专", "本科", "硕士", "博士"]


def _load_local_env() -> None:
    """Load simple KEY=VALUE entries without ever displaying or persisting secrets."""
    path = Path(".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_local_env()


st.set_page_config(page_title="简历筛查智能体 Demo", page_icon="📄", layout="wide")


def apply_app_styles() -> None:
    """Add a small visual system without changing Streamlit's core behavior."""
    st.markdown(
        """
        <style>
        .block-container {padding-top: 2rem; padding-bottom: 3rem; max-width: 1500px;}
        [data-testid="stMetric"] {
            background: var(--secondary-background-color);
            color: var(--text-color);
            border: 1px solid rgba(128, 128, 128, .28); border-radius: 14px; padding: 14px 16px;
            box-shadow: 0 3px 12px rgba(15, 23, 42, .04);
        }
        [data-testid="stMetricLabel"] {font-weight: 650;}
        [data-testid="stMetricLabel"], [data-testid="stMetricValue"] {color: var(--text-color);}
        .result-hero {
            padding: 22px 24px; margin: 8px 0 20px; border-radius: 18px;
            color: #f8fafc; background: linear-gradient(120deg, #0f766e, #0f4c81);
            box-shadow: 0 10px 28px rgba(15, 76, 129, .16);
        }
        .result-hero h2 {margin: 0 0 6px; font-size: 1.45rem; color: white;}
        .result-hero p {margin: 0; color: #dbeafe;}
        .candidate-card {
            padding: 16px 18px; margin-bottom: 10px; border: 1px solid #e2e8f0;
            border-left: 5px solid #14b8a6; border-radius: 12px;
            background: var(--secondary-background-color); color: var(--text-color);
        }
        .candidate-card strong {font-size: 1.08rem; color: var(--text-color);}
        .candidate-card .score {float: right; font-size: 1.3rem; font-weight: 750; color: #14b8a6;}
        .candidate-card .meta {margin-top: 6px; opacity: .72; font-size: .9rem;}
        .candidate-card .reason {margin-top: 9px; color: var(--text-color);}
        </style>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    ensure_dirs()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    retention_result = apply_resume_retention_policy()
    apply_app_styles()
    configure_model_access()
    st.title("简历筛查智能体 Demo")
    st.caption("硬约束先筛选，通过者按匹配分排序，并按招聘人数返回 Top N。")
    if retention_result["purged"]:
        st.warning(f"数据保留策略已自动删除 {len(retention_result['purged'])} 份超过保留期限的简历。")
    if retention_result["errors"]:
        st.error(f"数据保留策略有 {len(retention_result['errors'])} 项未能处理，请检查日志。")

    overview_metrics()
    tab_jobs, tab_ingest, tab_library, tab_match, tab_exports, tab_bad_cases = st.tabs(
        ["岗位库", "简历入库", "简历库", "批量筛查", "导出结果", "异常案例"]
    )

    with tab_jobs:
        render_job_tab()
    with tab_ingest:
        render_ingest_tab()
    with tab_library:
        render_resume_library_tab()
    with tab_match:
        render_match_tab()
    with tab_exports:
        render_exports_tab()
    with tab_bad_cases:
        render_bad_cases_tab()


def configure_model_access() -> None:
    st.sidebar.subheader("智能体模型")
    api_key = st.sidebar.text_input(
        "OpenAI API Key",
        type="password",
        help="仅保存在当前 Streamlit 会话和进程内存中，不写入项目文件。",
        key="openai_api_key_input",
    )
    if api_key:
        os.environ["OPENAI_API_KEY"] = api_key.strip()
    if os.getenv("OPENAI_API_KEY"):
        st.sidebar.success("分析智能体已就绪")
    else:
        st.sidebar.info("输入 API Key 后可使用简历分析智能体")
    st.sidebar.caption(f"简历自动保留期限：{resume_retention_days()} 天")


def resume_retention_days() -> int:
    value = os.getenv("RESUME_RETENTION_DAYS", "10")
    try:
        days = int(value)
    except ValueError as exc:
        raise ValueError("RESUME_RETENTION_DAYS 必须是整数。") from exc
    if days < 1:
        raise ValueError("RESUME_RETENTION_DAYS 必须大于 0。")
    return days


def apply_resume_retention_policy() -> dict:
    """Apply the configured retention period once per Streamlit session."""
    state_key = "resume_retention_result"
    if state_key not in st.session_state:
        st.session_state[state_key] = purge_expired_resumes(resume_retention_days())
    return st.session_state[state_key]


def overview_metrics() -> None:
    jobs = list_jobs()
    parsed_files = list((Path("data") / "resumes" / "parsed").glob("*/*/*.json"))
    export_files = list(EXPORT_DIR.glob("matches_*.json"))
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("岗位数", len(jobs))
    col2.metric("已入库简历", len(parsed_files))
    col3.metric("筛选方式", "Top N")
    col4.metric("导出批次", len(export_files))


def render_job_tab() -> None:
    left, right = st.columns([0.95, 1.05], gap="large")

    with left:
        st.subheader("新增或编辑岗位")
        jobs = list_jobs()
        edit_options = ["新建岗位"] + [job.job_id for job in jobs]
        edit_target = st.selectbox("编辑模式", edit_options, key="job_edit_target")
        editing_job = load_job(edit_target) if edit_target != "新建岗位" else None
        default_domain = editing_job.domain if editing_job else "金融开发"
        default_min_education = editing_job.min_education if editing_job else "本科"
        with st.form("job_form"):
            job_id = st.text_input("岗位 ID", value=editing_job.job_id if editing_job else "fintech_backend_engineer")
            title = st.text_input("岗位名称", value=editing_job.title if editing_job else "金融后端开发工程师")
            domain = st.selectbox("岗位领域", DOMAINS, index=DOMAINS.index(default_domain) if default_domain in DOMAINS else 0)
            min_education = st.selectbox(
                "最低学历",
                EDUCATION_LEVELS,
                index=EDUCATION_LEVELS.index(default_min_education) if default_min_education in EDUCATION_LEVELS else 2,
            )
            min_work_years = st.number_input(
                "最低工作年限",
                min_value=0.0,
                value=float(editing_job.min_work_years) if editing_job else 3.0,
                step=0.5,
            )
            use_min_age = st.checkbox("设置最低年龄", value=editing_job.min_age is not None if editing_job else False)
            min_age = st.number_input(
                "最低年龄",
                min_value=16,
                max_value=80,
                value=int(editing_job.min_age or 22) if editing_job else 22,
            ) if use_min_age else None
            use_max_age = st.checkbox("设置最高年龄", value=editing_job.max_age is not None if editing_job else True)
            max_age = st.number_input(
                "最高年龄",
                min_value=16,
                max_value=80,
                value=int(editing_job.max_age or 35) if editing_job else 35,
            ) if use_max_age else None
            required_skills = st.text_input(
                "必备能力/技能，逗号分隔",
                value=",".join(editing_job.required_skills) if editing_job else "Python,SQL,Redis",
            )
            preferred_skills = st.text_input(
                "加分能力/技能，逗号分隔",
                value=",".join(editing_job.preferred_skills) if editing_job else "Docker,FastAPI,风控",
            )
            keywords = st.text_input(
                "岗位关键词，逗号分隔",
                value=",".join(editing_job.keywords) if editing_job else "金融,支付,风控,接口,高并发",
            )
            description = st.text_area("岗位描述", value=editing_job.description if editing_job else "")
            responsibilities = st.text_area(
                "岗位职责，每行一条",
                value="\n".join(editing_job.responsibilities) if editing_job else "",
            )
            submitted = st.form_submit_button("保存岗位")

        if submitted:
            existing_weights = editing_job.weights if editing_job else {}
            job = JobRequirement(
                job_id=job_id.strip(),
                title=title.strip(),
                domain=domain,
                min_education=min_education,
                min_work_years=float(min_work_years),
                min_age=int(min_age) if min_age is not None else None,
                max_age=int(max_age) if max_age is not None else None,
                required_skills=parse_comma_separated_items(required_skills),
                preferred_skills=parse_comma_separated_items(preferred_skills),
                keywords=parse_comma_separated_items(keywords),
                description=description.strip(),
                responsibilities=parse_nonempty_lines(responsibilities),
                skill_requirements=editing_job.skill_requirements if editing_job else {},
                analysis_template=editing_job.analysis_template if editing_job else {},
                weights=existing_weights or {
                    "required_skills": 50,
                    "preferred_skills": 20,
                    "keywords": 20,
                    "domain": 10,
                },
            )
            path = save_job(job)
            st.success(f"岗位已保存: {path}")

    with right:
        st.subheader("岗位库")
        jobs = list_jobs()
        if not jobs:
            st.info("暂无岗位，请先新增岗位。")
            return
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "岗位ID": job.job_id,
                        "岗位": job.title,
                        "领域": job.domain,
                        "最低学历": job.min_education,
                        "最低年限": job.min_work_years,
                        "年龄": format_age_requirement(job),
                        "必备技能": "、".join(job.required_skills),
                    }
                    for job in jobs
                ]
            ),
            width="stretch",
            hide_index=True,
        )
        selected = st.selectbox("查看岗位 JSON", [job.job_id for job in jobs])
        st.json(asdict(load_job(selected)), expanded=False)


def render_ingest_tab() -> None:
    ocr_mode_label = st.selectbox(
        "视觉 OCR 模式",
        ["智能体自动选择", "规则自动选择", "始终使用视觉模型", "关闭"],
        help="智能体先调用文档探测 MCP 工具，再选择 Pandoc、pdfplumber 或视觉 OCR。",
    )
    ocr_mode = {
        "智能体自动选择": "agent",
        "规则自动选择": "auto",
        "始终使用视觉模型": "always",
        "关闭": "off",
    }[ocr_mode_label]
    st.subheader("上传简历并自动入库")
    received_date = st.date_input("简历收到日期", value=date.today())
    llm_review_enabled = st.checkbox(
        "启用 LLM 严格 Schema 核验",
        value=False,
        help="核验教育经历、工作时间线和项目能力证据；输出上限默认 4000 token。失败时保留规则解析结果。",
    )
    files = st.file_uploader(
        "上传简历文件",
        type=["txt", "md", "pdf", "docx", "png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
    )

    if st.button("解析并入库", type="primary", disabled=not files):
        rows = []
        for uploaded_file in files or []:
            date_upload_dir = UPLOAD_DIR / str(received_date)
            date_upload_dir.mkdir(parents=True, exist_ok=True)
            upload_path = safe_upload_path(date_upload_dir, uploaded_file.name)
            try:
                upload_path.write_bytes(uploaded_file.getbuffer())
                document = extract_document(upload_path, vision_mode=ocr_mode)
            except Exception as exc:
                case_id = save_bad_case(
                    category="extraction_failure",
                    stage="document_extraction",
                    error=exc,
                    source_file=upload_path,
                    context={"ocr_mode": ocr_mode, "received_date": str(received_date)},
                )
                rows.append(
                    {"状态": "失败", "文件": uploaded_file.name, "提取方式": "-", "警告": str(exc), "案例ID": case_id}
                )
                continue
            try:
                profile = parse_resume_document(document, upload_path, str(received_date))
            except Exception as exc:
                case_id = save_bad_case(
                    category="parsing_failure",
                    stage="resume_field_parsing",
                    error=exc,
                    source_file=upload_path,
                    context={
                        "extraction_method": document.extraction_method,
                        "document_warnings": document.warnings,
                        "received_date": str(received_date),
                    },
                )
                rows.append(
                    {"状态": "失败", "文件": uploaded_file.name, "提取方式": document.extraction_method, "警告": str(exc), "案例ID": case_id}
                )
                continue
            try:
                review_status = "未启用"
                if llm_review_enabled:
                    review_prompt = None
                    try:
                        from src.resume_agent.llm_resume_workflow import SYSTEM_PROMPT as review_prompt
                        from src.resume_agent.llm_resume_workflow import review_resume_with_llm

                        profile = review_resume_with_llm(document, profile)
                        review_status = "已核验"
                    except Exception as review_exc:
                        case_id = save_bad_case(
                            category="llm_review_failure",
                            stage="llm_schema_review",
                            error=review_exc,
                            source_file=upload_path,
                            resume_id=profile.metadata.resume_id,
                            prompt_name="resume_review_system_prompt",
                            prompt_snapshot=review_prompt,
                            model=os.getenv("RESUME_REVIEW_MODEL", "gpt-5.4-mini"),
                            context={"extraction_method": document.extraction_method},
                        )
                        review_status = f"已降级（案例 {case_id[:8]}）: {review_exc}"
                raw_path = archive_raw_resume(upload_path, profile.metadata.resume_id, str(received_date))
                attach_source_provenance(profile, upload_path, raw_path, document.extraction_method)
                parsed_path = save_resume(profile)
                rows.append(
                    {
                        "状态": "成功",
                        "文件": uploaded_file.name,
                        "提取方式": document.extraction_method,
                        "LLM核验": review_status,
                        "警告": "；".join(document.warnings),
                        "简历ID": profile.metadata.resume_id,
                        "姓名": profile.metadata.candidate_name,
                        "手机号": profile.metadata.phone or "未识别",
                        "邮箱": profile.metadata.email or "未识别",
                        "领域": profile.metadata.domain,
                        "学历": profile.education_level,
                        "年限": profile.work_years,
                        "JSON路径": str(parsed_path),
                    }
                )
            except Exception as exc:
                case_id = save_bad_case(
                    category="parsing_failure",
                    stage="resume_persistence",
                    error=exc,
                    source_file=upload_path,
                    resume_id=getattr(getattr(profile, "metadata", None), "resume_id", None),
                    context={"received_date": str(received_date)},
                )
                rows.append({"状态": "失败", "文件": uploaded_file.name, "提取方式": document.extraction_method, "警告": str(exc), "案例ID": case_id})

        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def render_resume_library_tab() -> None:
    st.subheader("按类别管理简历")
    records = iter_resume_records()
    if not records:
        st.info("暂无已入库简历。")
        return

    domains = ["全部"] + list_resume_domains()
    dates = ["全部"] + list_available_resume_dates()
    col1, col2 = st.columns(2)
    selected_domain = col1.selectbox("简历类别", domains)
    selected_date = col2.selectbox("收到日期", dates)

    filtered = []
    for data, path in records:
        metadata = data.get("metadata", {})
        if selected_domain != "全部" and metadata.get("domain") != selected_domain:
            continue
        if selected_date != "全部" and metadata.get("received_date") != selected_date:
            continue
        filtered.append((data, path))

    if not filtered:
        st.info("当前筛选条件下没有简历。")
        return

    st.dataframe(
        pd.DataFrame([build_resume_library_row(data, path) for data, path in filtered]),
        width="stretch",
        hide_index=True,
    )

    options = [data.get("metadata", {}).get("resume_id", "") for data, _ in filtered]
    selected_resume_id = st.selectbox(
        "选择要查看或删除的简历",
        options,
        format_func=lambda resume_id: format_resume_library_label(filtered, resume_id),
    )
    selected_data, selected_path = next(
        (item for item in filtered if item[0].get("metadata", {}).get("resume_id") == selected_resume_id),
        filtered[0],
    )
    with st.expander("查看简历 JSON", expanded=False):
        st.caption(str(selected_path))
        st.json(selected_data, expanded=False)

    confirm = st.checkbox(
        f"确认删除 {selected_data.get('metadata', {}).get('candidate_name', '未知候选人')} 的解析 JSON 和原始简历文件",
        key=f"delete_confirm_{selected_resume_id}",
    )
    if st.button("删除该简历", type="secondary", disabled=not confirm, key=f"delete_{selected_resume_id}"):
        result = delete_resume(selected_resume_id)
        st.success(f"已删除 {len(result['deleted'])} 个文件。")
        st.cache_data.clear()
        st.rerun()


def render_match_tab() -> None:
    st.subheader("批量筛查")
    jobs = list_jobs()
    if not jobs:
        st.warning("请先在岗位库中创建岗位。")
        return

    dates = list_available_resume_dates()
    domains = list_resume_domains()
    col1, col2, col3 = st.columns(3)
    scope = col1.radio("筛查范围", ["按类别", "按日期"], horizontal=True)
    if scope == "按类别":
        selected_scope_value = col2.selectbox("简历类别", domains if domains else DOMAINS)
    else:
        selected_scope_value = col2.selectbox("简历收到日期", dates if dates else [str(date.today())])
    job_id = col3.selectbox("目标岗位", [job.job_id for job in jobs])
    pool_col1, pool_col2 = st.columns(2)
    top_k = int(pool_col1.number_input("招聘人数 Top N", min_value=1, value=2, step=1))
    reserve_percent = int(
        pool_col2.slider("储备名单比例（占 Top K）", min_value=0, max_value=50, value=10, step=1)
    )
    scoring_label = st.radio(
        "软约束评分路径",
        ["本地规则评分", "LLM 语义查验"],
        horizontal=True,
        help="两条路径都会先执行本地硬约束；LLM 只评估硬约束通过者，会产生模型调用费用。",
    )
    scoring_mode = "llm" if scoring_label == "LLM 语义查验" else "rules"
    result_key = f"batch_match:v6:{scope}:{selected_scope_value}:{job_id}:{scoring_mode}"

    if st.button("开始筛查", type="primary"):
        job = load_job(job_id)
        if scope == "按类别":
            from src.resume_agent.storage import load_resumes_by_domain

            resumes = load_resumes_by_domain(selected_scope_value)
            export_label = f"domain_{selected_scope_value}"
        else:
            resumes = load_resumes_by_date(selected_scope_value)
            export_label = selected_scope_value
        results = [match_resume(profile, str(path), job) for profile, path in resumes]
        if scoring_mode == "llm":
            from src.resume_agent.semantic_scorer import apply_llm_soft_score

            eligible = [result for result in results if result.hard_constraints_passed]
            semantic_failures = 0
            progress = st.progress(0, text="正在进行 LLM 软约束语义查验……")
            for index, result in enumerate(eligible, start=1):
                try:
                    apply_llm_soft_score(result, job)
                except Exception as exc:
                    from src.resume_agent.semantic_scorer import SOFT_SCORING_RUBRIC

                    save_bad_case(
                        category="semantic_scoring_failure",
                        stage="llm_soft_scoring",
                        error=exc,
                        source_file=get_match_field(result, "resume_json_path", ""),
                        resume_id=get_match_field(result, "resume_id", ""),
                        job_id=job.job_id,
                        prompt_name="llm_soft_scoring_rubric",
                        prompt_snapshot=SOFT_SCORING_RUBRIC,
                        model=os.getenv("SCORING_MODEL", os.getenv("ANALYSIS_MODEL", "gpt-5.4-mini")),
                        context={"job_id": job.job_id, "scoring_mode": scoring_mode},
                    )
                    semantic_failures += 1
                    setattr(result, "semantic_scoring_failed", True)
                    result.reasons.append("LLM 软评分失败：该候选人未进入本批次排名，请在异常案例中处理后重试。")
                progress.progress(index / max(1, len(eligible)), text=f"LLM 软评分 {index}/{len(eligible)}")
            progress.empty()
            if semantic_failures:
                st.warning(
                    f"本批次有 {semantic_failures} 位候选人的语义评分失败，已从排名和导出中排除；"
                    "详细错误已保存到异常案例库。"
                )
        primary, reserve = split_primary_and_reserve_candidates(results, top_k, reserve_percent)
        json_path, csv_path = save_match_export(export_label, job_id, primary)

        eligible_count = sum(1 for result in results if result.hard_constraints_passed)
        st.success(f"筛查完成：硬约束通过 {eligible_count} / {len(results)} 人，返回得分最高的 {len(primary)} 人。")
        st.caption(f"导出 JSON: {json_path}")
        st.caption(f"导出 CSV: {csv_path}")
        st.session_state[result_key] = results

    results = st.session_state.get(result_key, [])
    if results:
        primary, reserve = split_primary_and_reserve_candidates(results, top_k, reserve_percent)
        render_result_summary(results, primary, reserve, top_k)
        render_ranked_shortlist(primary, reserve)
        render_candidate_comparison(primary + reserve, key_prefix="current_compare")
        with st.expander("查看全部候选人筛查明细", expanded=False):
            render_match_results(results)
        render_candidate_review(primary, key_prefix="current_primary", title="人工调取预选简历")
        render_candidate_review(reserve, key_prefix="current_reserve", title="人工调取储备简历")


def render_exports_tab() -> None:
    st.subheader("已导出的通过清单")
    files = sorted(EXPORT_DIR.glob("matches_*.json"), reverse=True)
    if not files:
        st.info("暂无导出结果。")
        return

    selected = st.selectbox("选择导出批次", files, format_func=lambda path: path.name)
    data = json.loads(selected.read_text(encoding="utf-8"))
    if data:
        st.dataframe(build_export_table_rows(data), width="stretch", hide_index=True)
        render_candidate_review(data, key_prefix=f"export_{selected.stem}", title="人工调取合格简历")
    else:
        st.info("该批次没有通过初筛的候选人。")
    with st.expander("查看原始 JSON"):
        st.json(data, expanded=False)


def render_bad_cases_tab() -> None:
    st.subheader("异常案例库")
    st.caption("自动收集提取、解析和 LLM 流程失败，供后续调试、提示词优化和回归测试使用。")
    with st.expander("手动记录异常案例", expanded=False):
        with st.form("manual_bad_case_form"):
            manual_category = st.selectbox(
                "案例类别",
                list(CATEGORY_LABELS),
                format_func=lambda value: CATEGORY_LABELS[value],
            )
            manual_col1, manual_col2 = st.columns(2)
            manual_resume_id = manual_col1.text_input("简历 ID（可选）")
            manual_job_id = manual_col2.text_input("岗位 ID（可选）")
            manual_description = st.text_area("问题描述", help="说明实际结果、期望结果或失败现象。")
            manual_prompt = st.text_area("相关 Prompt（可选）")
            manual_submit = st.form_submit_button("保存异常案例", type="primary")
        if manual_submit:
            if not manual_description.strip():
                st.error("请填写问题描述。")
            else:
                case_id = save_bad_case(
                    category=manual_category,
                    stage="manual_review",
                    error=RuntimeError(manual_description.strip()),
                    resume_id=manual_resume_id.strip() or None,
                    job_id=manual_job_id.strip() or None,
                    prompt_name="manual_prompt" if manual_prompt.strip() else None,
                    prompt_snapshot=manual_prompt.strip() or None,
                    context={"capture_method": "manual"},
                )
                st.success(f"异常案例已保存：{case_id}")

    category_options = {"全部": None} | {label: key for key, label in CATEGORY_LABELS.items()}
    status_options = {"全部": None, "待处理": "open", "已解决": "resolved", "已忽略": "ignored"}
    col1, col2 = st.columns(2)
    category_label = col1.selectbox("失败类别", list(category_options))
    status_label = col2.selectbox("处理状态", list(status_options))
    cases = list_bad_cases(category_options[category_label], status_options[status_label])

    if not cases:
        st.info("当前筛选条件下没有异常案例。")
        return

    counts = {key: 0 for key in CATEGORY_LABELS}
    for item in list_bad_cases():
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    key_categories = list(CATEGORY_LABELS.items())[:5]
    metrics = st.columns(len(key_categories))
    for column, (key, label) in zip(metrics, key_categories):
        column.metric(label, counts.get(key, 0))

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "时间": item["created_at"],
                    "类别": CATEGORY_LABELS.get(item["category"], item["category"]),
                    "阶段": item["stage"],
                    "文件": Path(item["source_file"]).name if item["source_file"] else "—",
                    "简历ID": item["resume_id"] or "—",
                    "岗位ID": item["job_id"] or "—",
                    "错误": f"{item['error_type']}: {item['error_message']}",
                    "状态": {"open": "待处理", "resolved": "已解决", "ignored": "已忽略"}.get(item["status"], item["status"]),
                    "案例ID": item["case_id"],
                }
                for item in cases
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    selected = st.selectbox(
        "查看案例详情",
        cases,
        format_func=lambda item: (
            f"{CATEGORY_LABELS.get(item['category'], item['category'])} · "
            f"{item['error_type']} · {item['case_id'][:8]}"
        ),
        key="bad_case_detail",
    )
    detail_left, detail_right = st.columns([1.2, 0.8])
    with detail_left:
        st.markdown("#### 错误信息")
        st.code(selected["error_message"] or "—")
        context = json.loads(selected["context_json"] or "{}")
        if context:
            st.markdown("#### 运行上下文")
            st.json(context, expanded=True)
        if selected["prompt_snapshot"]:
            with st.expander(f"查看 Prompt：{selected['prompt_name'] or '未命名'}"):
                st.code(selected["prompt_snapshot"])
        with st.expander("查看 Traceback"):
            st.code(selected["traceback_text"] or "—")
    with detail_right:
        st.markdown("#### 案例管理")
        st.write("**案例 ID：**", selected["case_id"])
        st.write("**模型：**", selected["model"] or "—")
        new_status = st.selectbox(
            "处理状态",
            ["open", "resolved", "ignored"],
            index=["open", "resolved", "ignored"].index(selected["status"]),
            format_func=lambda value: {"open": "待处理", "resolved": "已解决", "ignored": "已忽略"}[value],
            key=f"bad_case_status_{selected['case_id']}",
        )
        if st.button("保存状态", key=f"save_bad_case_{selected['case_id']}"):
            update_bad_case_status(selected["case_id"], new_status)
            st.success("案例状态已更新。")
            st.rerun()


def render_match_results(results) -> None:
    if not results:
        st.info("该日期暂无已入库简历。")
        return

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "姓名": get_match_field(result, "candidate_name", "未知"),
                    "手机号": get_match_field(result, "phone", "") or "未识别",
                    "邮箱": get_match_field(result, "email", "") or "未识别",
                    "简历ID": get_match_field(result, "resume_id", ""),
                    "基础分（100分制）": get_match_field(
                        result, "base_score", get_match_field(result, "score", 0)
                    ),
                    "加分": get_match_field(result, "bonus_score", 0),
                    "总分": get_match_field(result, "score", 0),
                    "硬约束": "通过" if get_match_field(result, "hard_constraints_passed", False) else "失败",
                    "候选资格": (
                        "符合" if get_match_field(result, "hard_constraints_passed", False) else "淘汰"
                    ),
                    "原因": "；".join(get_match_field(result, "reasons", [])),
                }
                for result in results
            ]
        ),
        width="stretch",
        hide_index=True,
    )


def render_result_summary(results, primary, reserve, top_k: int) -> None:
    """Make the screening outcome immediately visible before any detail tables."""
    total = len(results)
    passed = sum(bool(get_match_field(item, "hard_constraints_passed", False)) for item in results)
    pass_rate = (passed / total * 100) if total else 0
    best_score = max((get_match_field(item, "score", 0) for item in primary), default=0)
    st.markdown(
        f"""
        <div class="result-hero">
          <h2>筛查结果已生成</h2>
          <p>从 {total} 份简历中选出 {len(primary)} 位预选候选人，另有 {len(reserve)} 位进入储备名单。</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("参与筛查", f"{total} 人")
    col2.metric("硬约束通过", f"{passed} 人", f"通过率 {pass_rate:.0f}%")
    col3.metric("预选名额", f"{len(primary)} / {top_k}")
    col4.metric("预选最高分", f"{best_score:g}")


def render_ranked_shortlist(primary, reserve) -> None:
    """Show the decision list as prominent, scan-friendly ranked cards."""
    st.markdown("### 推荐名单")
    if not primary:
        st.warning("没有候选人同时满足岗位的全部硬约束。可在下方明细中查看淘汰原因。")
    for index, item in enumerate(primary, start=1):
        reasons = escape("；".join(get_match_field(item, "reasons", [])) or "暂无匹配说明")
        candidate_name = escape(str(get_match_field(item, "candidate_name", "未知")))
        resume_id = escape(str(get_match_field(item, "resume_id", "")))
        st.markdown(
            f"""
            <div class="candidate-card">
              <span class="score">{get_match_field(item, 'score', 0):g} 分</span>
              <strong>#{index} · {candidate_name}</strong>
              <div class="meta">预选 · 基础分 {get_match_field(item, 'base_score', get_match_field(item, 'score', 0)):g}
              + 加分 {get_match_field(item, 'bonus_score', 0):g} · {resume_id}</div>
              <div class="reason">{reasons}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    if reserve:
        with st.expander(f"查看储备名单（{len(reserve)} 人）"):
            render_candidate_pool(reserve, "储备候选人")


def render_candidate_comparison(candidates, key_prefix: str) -> None:
    """Let reviewers compare the strongest candidates on one compact matrix."""
    if len(candidates) < 2:
        return
    st.markdown("### 候选人对比")
    st.caption("选择 2–4 人，横向比较分数、技能和入选依据。")
    default = candidates[: min(3, len(candidates))]
    selected = st.multiselect(
        "选择要对比的候选人",
        candidates,
        default=default,
        max_selections=4,
        format_func=lambda item: (
            f"{get_match_field(item, 'candidate_name', '未知')} · "
            f"{get_match_field(item, 'score', 0):g} 分"
        ),
        key=f"{key_prefix}_{REVIEW_STATE_VERSION}",
    )
    if len(selected) < 2:
        st.info("请至少选择 2 位候选人进行对比。")
        return

    columns = {}
    for item in selected:
        name = get_match_field(item, "candidate_name", "未知")
        resume_id = get_match_field(item, "resume_id", "")
        column_name = f"{name} · {resume_id[-6:]}" if resume_id else name
        profile = load_candidate_comparison_profile(get_match_field(item, "resume_json_path", ""))
        columns[column_name] = {
            "总分": get_match_field(item, "score", 0),
            "基础分": get_match_field(item, "base_score", get_match_field(item, "score", 0)),
            "语义加分": get_match_field(item, "bonus_score", 0),
            "硬约束": "✅ 通过" if get_match_field(item, "hard_constraints_passed", False) else "❌ 未通过",
            "学历": profile.get("education_level", "未知"),
            "工作年限": f"{profile.get('work_years', 0):g} 年",
            "核心技能": "、".join(profile.get("skills", [])[:8]) or "—",
            "匹配依据": "；".join(get_match_field(item, "reasons", [])) or "—",
        }
    st.dataframe(pd.DataFrame(columns), width="stretch")


def load_candidate_comparison_profile(path_value: str) -> dict:
    """Read only the safe, local profile fields used by the comparison matrix."""
    path = _safe_project_file(path_value, {".json"})
    if path is None:
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def build_resume_library_row(data: dict, path: Path) -> dict:
    """把单份简历 JSON 转成简历库表格的一行。"""
    metadata = data.get("metadata", {})
    return {
        "姓名": metadata.get("candidate_name", "未知"),
        "手机号": metadata.get("phone") or "未识别",
        "邮箱": metadata.get("email") or "未识别",
        "简历ID": metadata.get("resume_id", ""),
        "类别": metadata.get("domain", ""),
        "收到日期": metadata.get("received_date", ""),
        "学历": data.get("education_level") or "未知",
        "年龄": f"{data['age']} 岁" if data.get("age") is not None else "未知",
        "工作年限": data.get("work_years", 0),
        "技能": "、".join(data.get("skills", [])[:8]),
        "JSON路径": str(path),
    }


def format_resume_library_label(records: list[tuple[dict, Path]], resume_id: str) -> str:
    """生成简历下拉框中用于人工识别候选人的展示标签。"""
    for data, _ in records:
        metadata = data.get("metadata", {})
        if metadata.get("resume_id") == resume_id:
            return (
                f"{metadata.get('candidate_name', '未知候选人')} · "
                f"{metadata.get('domain', '未分类')} · "
                f"{metadata.get('received_date', '')} · {resume_id}"
            )
    return resume_id


def split_primary_and_reserve_candidates(results, top_k: int, reserve_percent: int):
    """按总分切分预选名单和储备名单。"""
    eligible = sorted(
        (
            result
            for result in results
            if get_match_field(result, "hard_constraints_passed", False)
            and not get_match_field(result, "semantic_scoring_failed", False)
        ),
        key=lambda result: (
            -get_match_field(result, "score", 0),
            get_match_field(result, "resume_id", ""),
        ),
    )
    reserve_size = (top_k * reserve_percent + 99) // 100
    return eligible[:top_k], eligible[top_k : top_k + reserve_size]


def render_candidate_pool(candidates, title: str) -> None:
    st.markdown(f"#### {title}")
    if not candidates:
        st.info(f"当前没有{title}候选人。")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "排名": index,
                    "姓名": get_match_field(item, "candidate_name", "未知"),
                    "简历ID": get_match_field(item, "resume_id", ""),
                    "基础分": get_match_field(item, "base_score", get_match_field(item, "score", 0)),
                    "加分": get_match_field(item, "bonus_score", 0),
                    "总分": get_match_field(item, "score", 0),
                    "岗位": get_match_field(item, "job_title", ""),
                }
                for index, item in enumerate(candidates, start=1)
            ]
        ),
        width="stretch",
        hide_index=True,
    )


def render_candidate_review(candidates, key_prefix: str, title: str) -> None:
    """Allow a reviewer to explicitly open one qualified resume at a time."""
    if not candidates:
        st.info("本批次没有可供人工查看的合格简历。")
        return

    candidates = [refresh_legacy_candidate_score(item) for item in candidates]

    st.markdown(f"### {title}")

    def value(item, name: str, default=None):
        return get_match_field(item, name, default)

    selected = st.selectbox(
        "选择候选人",
        candidates,
        format_func=lambda item: (
            f"{value(item, 'candidate_name', '未知候选人')} · "
            f"总分 {value(item, 'score', 0)}（基础 {value(item, 'base_score', value(item, 'score', 0))} "
            f"+ 加分 {value(item, 'bonus_score', 0)}）· {value(item, 'resume_id', '')}"
        ),
        key=f"{key_prefix}_{REVIEW_STATE_VERSION}_candidate",
    )
    resume_path = _safe_project_file(value(selected, "resume_json_path", ""), {".json"})
    if resume_path is None:
        st.error("候选人 JSON 文件不存在或不在项目目录内。")
        return

    data = json.loads(resume_path.read_text(encoding="utf-8"))
    from src.resume_agent.storage import backfill_derived_fields

    backfill_derived_fields(data)
    metadata = data.get("metadata", {})
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("姓名", metadata.get("candidate_name", "未知"))
    col2.metric(
        "匹配总分",
        value(selected, "score", 0),
        delta=f"加分 +{value(selected, 'bonus_score', 0)}",
    )
    col3.metric("学历", data.get("education_level") or "未知")
    age = data.get("age")
    if age is None:
        from src.resume_agent.parser import extract_age

        age = extract_age(data.get("raw_text", ""))
    col4.metric("年龄/年限", f"{age if age is not None else '未知'} 岁 / {data.get('work_years', 0):g} 年")

    st.write("**联系方式：**", metadata.get("phone") or "未识别", " · ", metadata.get("email") or "未识别")
    st.write("**技能：**", "、".join(data.get("skills", [])) or "未识别")
    st.write("**匹配理由：**", "；".join(value(selected, "reasons", [])) or "无")
    analysis_key = (
        f"{key_prefix}_{REVIEW_STATE_VERSION}_analysis_"
        f"{value(selected, 'resume_id', '')}"
    )
    if st.button("分析智能体复核当前简历", key=f"{analysis_key}_button"):
        from src.resume_agent.langchain_agent.resume_analysis_agent import analyze_resume

        with st.spinner("分析智能体正在读取简历、岗位与匹配证据……"):
            st.session_state[analysis_key] = analyze_resume(
                value(selected, "resume_id", ""),
                value(selected, "job_id", ""),
            )
    if analysis_key in st.session_state:
        st.markdown("#### 分析智能体意见")
        st.write(st.session_state[analysis_key])
    with st.expander("查看本地原始简历文本", expanded=True):
        source_payload = load_resume_source_text(value(selected, "resume_id", ""))
        st.caption(
            f"来源：{source_payload['source_file']} · 提取方式：{source_payload['extraction_method']}"
        )
        st.text(source_payload["text"])
        for warning in source_payload.get("warnings", []):
            st.warning(warning)

    source_path = _safe_project_file(
        metadata.get("source_file", ""),
        {".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".webp"},
    )
    if source_path:
        st.download_button(
            "调取原始简历文件",
            data=source_path.read_bytes(),
            file_name=source_path.name,
            key=(
                f"{key_prefix}_{REVIEW_STATE_VERSION}_download_"
                f"{value(selected, 'resume_id', '')}"
            ),
        )


def _safe_project_file(path_value: str, suffixes: set[str]) -> Path | None:
    if not path_value:
        return None
    path = Path(path_value)
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    root = Path.cwd().resolve()
    if root not in path.parents or path.suffix.lower() not in suffixes or not path.is_file():
        return None
    return path


def safe_upload_path(directory: Path, filename: str) -> Path:
    """Return a path constrained to the intended upload directory."""
    safe_name = Path(filename.replace("\\", "/")).name
    if not safe_name or safe_name in {".", ".."}:
        raise ValueError("上传文件名无效。")
    root = directory.resolve()
    candidate = (root / safe_name).resolve()
    if root not in candidate.parents:
        raise ValueError("上传文件路径超出允许目录。")
    return candidate


def get_match_field(item, name: str, default=None):
    """兼容 dataclass 和历史导出 dict 的匹配结果取值。"""
    return item.get(name, default) if isinstance(item, dict) else getattr(item, name, default)


def refresh_legacy_candidate_score(item):
    """用当前评分模型刷新旧导出记录中的分数字段。"""
    if not isinstance(item, dict):
        return item
    if item.get("semantic_bonus_evaluated"):
        return item
    resume_id = item.get("resume_id")
    job_id = item.get("job_id")
    if not resume_id or not job_id:
        return item
    current = load_current_match_snapshot(resume_id, job_id)
    return item | current


@st.cache_data(show_spinner=False)
def load_current_match_snapshot(resume_id: str, job_id: str) -> dict:
    from src.resume_agent.mcp_tools import match_resume_to_job

    return match_resume_to_job(resume_id, job_id)["match"]


@st.cache_data(show_spinner=False)
def load_resume_source_text(resume_id: str) -> dict:
    from src.resume_agent.mcp_tools import get_resume_source_text

    return get_resume_source_text(resume_id)


def list_available_resume_dates() -> list[str]:
    """列出本地简历库中已经存在的收到日期。"""
    root = Path("data") / "resumes" / "parsed"
    if not root.exists():
        return []
    return sorted([path.name for path in root.iterdir() if path.is_dir()], reverse=True)


def parse_comma_separated_items(value: str) -> list[str]:
    """解析岗位表单里的逗号分隔字段。"""
    return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]


def parse_nonempty_lines(value: str) -> list[str]:
    """解析岗位职责等按行填写的文本。"""
    return [line.strip() for line in value.splitlines() if line.strip()]


def format_age_requirement(job: JobRequirement) -> str:
    """把岗位年龄上下限格式化成表格中可读的文本。"""
    if job.min_age is None and job.max_age is None:
        return "不限"
    if job.min_age is None:
        return f"<= {job.max_age}"
    if job.max_age is None:
        return f">= {job.min_age}"
    return f"{job.min_age}-{job.max_age}"


def build_export_table_rows(data: list[dict]) -> pd.DataFrame:
    """把导出 JSON 转成 Streamlit 展示用表格。"""
    return pd.DataFrame(
        [
            {
                "姓名": item["candidate_name"],
                "手机号": item.get("phone") or "未识别",
                "邮箱": item.get("email") or "未识别",
                "简历ID": item["resume_id"],
                "岗位": item["job_title"],
                "分数": item["score"],
                "硬约束": "通过" if item.get("hard_constraints_passed") else "失败",
                "JSON路径": item["resume_json_path"],
            }
            for item in data
        ]
    )


if __name__ == "__main__":
    main()
