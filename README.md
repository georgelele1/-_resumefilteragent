# 简历筛查智能体原型

这是一个本地 JSON 文件版的简历初筛智能体原型，面向 HR 的快速初筛核验流程。

## 核心流程

1. 导入简历文件，提取文本并生成结构化 JSON。
2. 自动生成简历 ID、metadata、领域分类，并按收到日期归档。
3. 岗位库使用 JSON 描述岗位要求、入职基本要求和评分权重。
4. 按指定日期批量匹配简历与岗位，先检查硬约束，再做软约束评分。
5. 硬约束通过且软评分达到 70 分以上的候选人进入导出清单。

## 目录

```text
data/
  jobs/                       # 岗位数据库，每个岗位一个 JSON
  uploads/YYYY-MM-DD/         # Streamlit 上传缓存，按收到日期分类
  resumes/
    raw/YYYY-MM-DD/           # 原始简历归档，按收到日期分类
    parsed/YYYY-MM-DD/domain/ # 简历 JSON 数据库
exports/                      # 匹配结果导出
src/resume_agent/             # 核心代码
samples/                      # 示例简历
```

## 快速运行

```powershell
python -m src.resume_agent.cli init-samples
python -m src.resume_agent.cli ingest samples\resume_zhang_san.txt --received-date 2026-07-11
python -m src.resume_agent.cli match --date 2026-07-11 --job-id fintech_backend_engineer
```

导出结果会生成在 `exports/` 目录。

## Streamlit Demo

```powershell
streamlit run app.py
```

Demo 页面包含：

- 岗位库：新增或更新岗位硬约束和软评分配置。
- 简历入库：上传 TXT、MD、PDF、DOCX 简历并解析归档。
- 批量筛查：选择收到日期和岗位，执行“硬约束 + 软评分”的两步筛查。
- 导出结果：查看通过初筛的 JSON/CSV 批次。

## MCP Server

本项目提供了一个本地 stdio MCP server，方便智能体按工具调用简历库和岗位匹配能力：

```powershell
python -m src.resume_agent.mcp_server
```

主要工具包括 `fetch_resume_metadata`、`get_resume_json`、`fetch_jobs`、`match_resume_to_job`、`match_date_to_job`。详细说明见 [MCP.md](MCP.md)。

## 后续可扩展点

- PDF/DOCX/OCR：当前代码预留了提取接口，可接入 `pypdf`、`python-docx`、PaddleOCR 或云 OCR。
- LLM 解析：当前用规则解析做原型，可替换为“文本 + OCR 结果 -> 标准 JSON”的模型调用。
- 数据库：当前是文件型 JSON 数据库，可迁移到 SQLite、PostgreSQL、MongoDB 或对象存储。
- 联机导出：当前导出 CSV/JSON，可对接 ATS、飞书、企业微信、邮件或 HR 系统 API。

## 筛查规则

筛查分两步：

1. 硬约束匹配：学历、年龄、最低工作年限等必须全部符合；任一失败则直接淘汰，不进入软评分。
2. 软约束评分：在硬约束通过后，按必备能力、加分能力、岗位关键词、领域分类等维度打分；70 分以上初筛通过。
