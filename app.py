from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from src.resume_agent.extractor import extract_document
from src.resume_agent.matcher import PASS_SCORE, match_resume
from src.resume_agent.models import JobRequirement
from src.resume_agent.parser import parse_resume_document
from src.resume_agent.storage import (
    EXPORT_DIR,
    archive_raw_resume,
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
)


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


def main() -> None:
    ensure_dirs()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    configure_model_access()
    st.title("简历筛查智能体 Demo")
    st.caption("硬约束先筛选，软约束 70 分以上进入初筛通过清单。")

    overview_metrics()
    tab_jobs, tab_ingest, tab_library, tab_match, tab_exports = st.tabs(
        ["岗位库", "简历入库", "简历库", "批量筛查", "导出结果"]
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


def overview_metrics() -> None:
    jobs = list_jobs()
    parsed_files = list((Path("data") / "resumes" / "parsed").glob("*/*/*.json"))
    export_files = list(EXPORT_DIR.glob("matches_*.json"))
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("岗位数", len(jobs))
    col2.metric("已入库简历", len(parsed_files))
    col3.metric("通过线", f"{PASS_SCORE:.0f}分")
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
                required_skills=split_items(required_skills),
                preferred_skills=split_items(preferred_skills),
                keywords=split_items(keywords),
                description=description.strip(),
                responsibilities=split_lines(responsibilities),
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
                        "年龄": age_range_label(job),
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
            upload_path = date_upload_dir / uploaded_file.name
            upload_path.write_bytes(uploaded_file.getbuffer())
            try:
                document = extract_document(upload_path, vision_mode=ocr_mode)
                profile = parse_resume_document(document, upload_path, str(received_date))
                raw_path = archive_raw_resume(upload_path, profile.metadata.resume_id, str(received_date))
                profile.metadata.source_file = str(raw_path)
                parsed_path = save_resume(profile)
                rows.append(
                    {
                        "状态": "成功",
                        "文件": uploaded_file.name,
                        "简历ID": profile.metadata.resume_id,
                        "姓名": profile.metadata.candidate_name,
                        "领域": profile.metadata.domain,
                        "学历": profile.education_level,
                        "年限": profile.work_years,
                        "JSON路径": str(parsed_path),
                    }
                )
            except Exception as exc:  # Streamlit demo keeps per-file failures visible.
                rows.append({"状态": "失败", "文件": uploaded_file.name, "错误": str(exc)})

        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def render_resume_library_tab() -> None:
    st.subheader("按类别管理简历")
    records = iter_resume_records()
    if not records:
        st.info("暂无已入库简历。")
        return

    domains = ["全部"] + list_resume_domains()
    dates = ["全部"] + available_resume_dates()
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
        pd.DataFrame([resume_library_row(data, path) for data, path in filtered]),
        width="stretch",
        hide_index=True,
    )

    options = [data.get("metadata", {}).get("resume_id", "") for data, _ in filtered]
    selected_resume_id = st.selectbox(
        "选择要查看或删除的简历",
        options,
        format_func=lambda resume_id: library_resume_label(filtered, resume_id),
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
        try:
            result = delete_resume(selected_resume_id)
            st.success(f"已删除 {len(result['deleted'])} 个文件。")
            st.cache_data.clear()
            st.rerun()
        except Exception as exc:
            st.error(f"删除失败：{exc}")


def render_match_tab() -> None:
    st.subheader("批量筛查")
    jobs = list_jobs()
    if not jobs:
        st.warning("请先在岗位库中创建岗位。")
        return

    dates = available_resume_dates()
    domains = list_resume_domains()
    col1, col2, col3 = st.columns(3)
    scope = col1.radio("筛查范围", ["按类别", "按日期"], horizontal=True)
    if scope == "按类别":
        selected_scope_value = col2.selectbox("简历类别", domains if domains else DOMAINS)
    else:
        selected_scope_value = col2.selectbox("简历收到日期", dates if dates else [str(date.today())])
    job_id = col3.selectbox("目标岗位", [job.job_id for job in jobs])
    pool_col1, pool_col2 = st.columns(2)
    top_k = int(pool_col1.number_input("预选人数 Top K", min_value=1, value=100, step=1))
    reserve_percent = int(
        pool_col2.slider("储备名单比例（占 Top K）", min_value=0, max_value=50, value=10, step=1)
    )
    semantic_bonus = st.checkbox(
        "启用语义智能体加分",
        value=False,
        help="逐份读取项目和工作经历，按具体证据评估加分能力；会产生模型调用费用。",
    )
    # Version the cache key so objects created before a MatchResult schema change
    # are never reused after Streamlit hot reloads the application.
    result_key = f"batch_match:v4:{scope}:{selected_scope_value}:{job_id}"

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
        if semantic_bonus:
            from src.resume_agent.semantic_scorer import apply_semantic_bonus

            eligible = [result for result in results if result.passed]
            progress = st.progress(0, text="正在进行项目/经历语义加分……")
            for index, result in enumerate(eligible, start=1):
                try:
                    apply_semantic_bonus(result, job)
                except Exception as exc:
                    result.soft_score_reasons.append(f"语义加分失败: {exc}")
                    result.reasons = result.hard_constraint_reasons + result.soft_score_reasons
                progress.progress(index / max(1, len(eligible)), text=f"语义加分 {index}/{len(eligible)}")
            progress.empty()
        passed = [result for result in results if result.passed]
        json_path, csv_path = save_match_export(export_label, job_id, passed)

        st.success(f"筛查完成，通过 {len(passed)} / {len(results)} 份简历。")
        st.caption(f"导出 JSON: {json_path}")
        st.caption(f"导出 CSV: {csv_path}")
        st.session_state[result_key] = results

    results = st.session_state.get(result_key, [])
    if results:
        render_match_results(results)
        primary, reserve = build_candidate_pools(results, top_k, reserve_percent)
        st.caption(
            f"合格候选人按分数排序：预选 {len(primary)} 人；"
            f"储备 {len(reserve)} 人（目标 {reserve_percent}%）。"
        )
        render_candidate_pool(primary, "预选名单")
        render_candidate_pool(reserve, "储备名单")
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
        st.dataframe(export_rows(data), width="stretch", hide_index=True)
        render_candidate_review(data, key_prefix=f"export_{selected.stem}", title="人工调取合格简历")
    else:
        st.info("该批次没有通过初筛的候选人。")
    with st.expander("查看原始 JSON"):
        st.json(data, expanded=False)


def render_match_results(results) -> None:
    if not results:
        st.info("该日期暂无已入库简历。")
        return

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "姓名": _match_value(result, "candidate_name", "未知"),
                    "简历ID": _match_value(result, "resume_id", ""),
                    "基础分（100分制）": _match_value(
                        result, "base_score", _match_value(result, "score", 0)
                    ),
                    "加分": _match_value(result, "bonus_score", 0),
                    "总分": _match_value(result, "score", 0),
                    "硬约束": "通过" if _match_value(result, "hard_constraints_passed", False) else "失败",
                    "初筛": "通过" if _match_value(result, "passed", False) else "淘汰",
                    "原因": "；".join(_match_value(result, "reasons", [])),
                }
                for result in results
            ]
        ),
        width="stretch",
        hide_index=True,
    )


def resume_library_row(data: dict, path: Path) -> dict:
    metadata = data.get("metadata", {})
    return {
        "姓名": metadata.get("candidate_name", "未知"),
        "简历ID": metadata.get("resume_id", ""),
        "类别": metadata.get("domain", ""),
        "收到日期": metadata.get("received_date", ""),
        "学历": data.get("education_level") or "未知",
        "年龄": data.get("age") if data.get("age") is not None else "未知",
        "工作年限": data.get("work_years", 0),
        "技能": "、".join(data.get("skills", [])[:8]),
        "JSON路径": str(path),
    }


def library_resume_label(records: list[tuple[dict, Path]], resume_id: str) -> str:
    for data, _ in records:
        metadata = data.get("metadata", {})
        if metadata.get("resume_id") == resume_id:
            return (
                f"{metadata.get('candidate_name', '未知候选人')} · "
                f"{metadata.get('domain', '未分类')} · "
                f"{metadata.get('received_date', '')} · {resume_id}"
            )
    return resume_id


def build_candidate_pools(results, top_k: int, reserve_percent: int):
    eligible = sorted(
        (result for result in results if _match_value(result, "passed", False)),
        key=lambda result: (
            -_match_value(result, "score", 0),
            _match_value(result, "resume_id", ""),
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
                    "姓名": _match_value(item, "candidate_name", "未知"),
                    "简历ID": _match_value(item, "resume_id", ""),
                    "基础分": _match_value(item, "base_score", _match_value(item, "score", 0)),
                    "加分": _match_value(item, "bonus_score", 0),
                    "总分": _match_value(item, "score", 0),
                    "岗位": _match_value(item, "job_title", ""),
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

    candidates = [refresh_candidate_score(item) for item in candidates]

    st.markdown(f"### {title}")

    def value(item, name: str, default=None):
        return _match_value(item, name, default)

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

    st.write("**技能：**", "、".join(data.get("skills", [])) or "未识别")
    st.write("**匹配理由：**", "；".join(value(selected, "reasons", [])) or "无")
    analysis_key = (
        f"{key_prefix}_{REVIEW_STATE_VERSION}_analysis_"
        f"{value(selected, 'resume_id', '')}"
    )
    if st.button("分析智能体复核当前简历", key=f"{analysis_key}_button"):
        try:
            from src.resume_agent.langchain_agent.resume_analysis_agent import analyze_resume

            with st.spinner("分析智能体正在读取简历、岗位与匹配证据……"):
                st.session_state[analysis_key] = analyze_resume(
                    value(selected, "resume_id", ""),
                    value(selected, "job_id", ""),
                )
        except Exception as exc:
            st.session_state[analysis_key] = f"分析失败：{exc}"
    if analysis_key in st.session_state:
        st.markdown("#### 分析智能体意见")
        st.write(st.session_state[analysis_key])
    with st.expander("查看本地原始简历文本", expanded=True):
        try:
            source_payload = load_resume_source_text(value(selected, "resume_id", ""))
            st.caption(
                f"来源：{source_payload['source_file']} · 提取方式：{source_payload['extraction_method']}"
            )
            st.text(source_payload["text"])
            for warning in source_payload.get("warnings", []):
                st.warning(warning)
        except Exception as exc:
            st.error(f"原始文本读取失败：{exc}")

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


def _match_value(item, name: str, default=None):
    return item.get(name, default) if isinstance(item, dict) else getattr(item, name, default)


def refresh_candidate_score(item):
    """Recalculate legacy export rows with the current scoring model."""
    if not isinstance(item, dict):
        return item
    if item.get("semantic_bonus_evaluated"):
        return item
    resume_id = item.get("resume_id")
    job_id = item.get("job_id")
    if not resume_id or not job_id:
        return item
    try:
        current = load_current_match(resume_id, job_id)
        return item | current
    except Exception:
        return item


@st.cache_data(show_spinner=False)
def load_current_match(resume_id: str, job_id: str) -> dict:
    from src.resume_agent.mcp_tools import match_resume_to_job

    return match_resume_to_job(resume_id, job_id)["match"]


@st.cache_data(show_spinner=False)
def load_resume_source_text(resume_id: str) -> dict:
    from src.resume_agent.mcp_tools import get_resume_source_text

    return get_resume_source_text(resume_id)


def available_resume_dates() -> list[str]:
    root = Path("data") / "resumes" / "parsed"
    if not root.exists():
        return []
    return sorted([path.name for path in root.iterdir() if path.is_dir()], reverse=True)


def split_items(value: str) -> list[str]:
    return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]


def split_lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def age_range_label(job: JobRequirement) -> str:
    if job.min_age is None and job.max_age is None:
        return "不限"
    if job.min_age is None:
        return f"<= {job.max_age}"
    if job.max_age is None:
        return f">= {job.min_age}"
    return f"{job.min_age}-{job.max_age}"


def export_rows(data: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "姓名": item["candidate_name"],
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
