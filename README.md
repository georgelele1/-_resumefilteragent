# 简历解析与筛查 Agent

这是一个面向 HR 初筛场景的简历解析智能体原型。它可以读取简历文件，提取结构化 JSON 信息，按收到日期和领域分类归档，并支持岗位硬约束筛查与软约束评分。

项目对应“简历解析智能体（Resume Parsing Agent）”实操任务，重点展示清晰的模块划分、可运行 demo、示例解析结果和后续可扩展思路。

## 功能概览

1. 简历入库：上传 TXT、MD、PDF、DOCX 简历，提取文本并生成结构化 JSON。
2. 日期分类：原始简历、上传缓存、解析 JSON 都按收到日期归档。
3. 自动 metadata：生成 `resume_id`、姓名、出生日期、收到日期、领域分类、原始文件路径。
4. 岗位库：使用 JSON 描述岗位硬约束、技能要求、关键词和评分权重。
5. 两步筛查：先检查学历、年龄、工作年限等硬约束；通过后再做软评分。
6. 批量匹配：按收到日期批量匹配某岗位，70 分以上进入初筛通过清单。
7. 导出结果：通过候选人可导出 JSON 和 CSV。
8. Demo 前端：提供 Streamlit 页面用于岗位维护、简历入库、批量筛查和结果查看。
9. Agent 编排：提供 MCP server 和 LangChain 结构，方便后续接入智能体平台。

## 技术选型

- Python：实现简历解析、JSON 存储、岗位匹配、CLI 和 Streamlit demo。
- Streamlit：快速构建可演示的 HR 操作界面。
- JSON 文件数据库：便于面试演示和代码审查，结构直观，后续可迁移到 SQLite/PostgreSQL/MongoDB。
- LangChain：作为可选编排层，把本地工具包装成 tools/chains/agent。
- MCP：作为智能体工具调用协议原型，让 Agent 可以按需读取简历 metadata、岗位 JSON 和匹配结果。
- 大模型 API：使用 OpenAI API。主模型 `gpt-5.5`（对话式筛查 Agent、单份复核分析），轻量模型 `gpt-5.4-mini`（文档提取路由、视觉 OCR、语义加分评审），与 `.env.example` 中的配置一致。选择原因：轻量模型成本低、支持结构化输出和视觉输入，足以覆盖 OCR、路由和证据抽取类任务；复核分析需要更强的推理和中文表达，交给主模型。

大模型在本项目中承担四类增强任务：文档提取路由（`OCR_MODE=agent` 时选择 pdfplumber/Pandoc/视觉 OCR）、扫描件视觉 OCR、软评分中"加分能力"的语义证据评审、单份候选人复核分析。硬约束判断和基础分评分始终是确定性规则，保证批量初筛可控、可解释、零模型成本。未设置 `OPENAI_API_KEY` 或将 `OCR_MODE` 设为 `auto`/`off` 时，入库和批量筛查全流程可离线运行（智能体路由会自动降级为确定性提取）。

## 目录结构

```text
data/
  jobs/                       # 岗位数据库，每个岗位一个 JSON
  uploads/YYYY-MM-DD/         # Streamlit 上传缓存，按收到日期分类
  resumes/
    raw/YYYY-MM-DD/           # 原始简历归档，按收到日期分类
    parsed/YYYY-MM-DD/domain/ # 简历 JSON 数据库
exports/                      # 匹配结果导出
samples/                      # 示例简历
samples/output/               # 示例解析结果和匹配导出（随仓库提交）
src/resume_agent/
  cli.py                      # CLI 入口
  extractor.py                # 文本/版面提取与 OCR 路由
  vision_extractor.py         # 视觉 OCR（扫描 PDF 和图片）
  parser.py                   # 简历字段抽取和领域分类
  models.py                   # Pydantic 数据模型
  matcher.py                  # 硬约束和基础分评分
  semantic_scorer.py          # LLM 语义加分评审
  storage.py                  # JSON 文件数据库
  mcp_server.py               # MCP server
  mcp_tools.py                # MCP/Agent 复用工具
  langchain_agent/            # LangChain tools/chains/agent
```

## 安装

建议使用 Python 3.10+。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

API Key 不要写入代码。需要调用大模型时使用环境变量：

```powershell
$env:OPENAI_API_KEY="你的 API Key"
```

## 快速运行

生成示例岗位和示例简历：

```powershell
python -m src.resume_agent.cli init-samples
```

导入示例简历：

```powershell
python -m src.resume_agent.cli ingest samples\resume_zhang_san.txt --received-date 2026-07-11
```

按日期批量匹配岗位：

```powershell
python -m src.resume_agent.cli match --date 2026-07-11 --job-id fintech_backend_engineer
```

导出结果会生成在 `exports/` 目录。

## Streamlit Demo

```powershell
streamlit run app.py
```

页面包含：

- 岗位库：新增或更新岗位硬约束和软评分配置。
- 简历入库：上传 TXT、MD、PDF、DOCX 简历并解析归档。
- 批量筛查：选择收到日期和岗位，执行“硬约束 + 软评分”的两步筛查。
- 导出结果：查看通过初筛的 JSON/CSV 批次。

## 示例解析结果

示例简历：`samples/resume_zhang_san.txt`

解析 JSON：`samples/output/parsed_resume_zhang_san.json`（运行时数据库位于 `data/resumes/parsed/`，该目录不随仓库提交）

匹配导出示例：`samples/output/matches_2026-07-11_fintech_backend_engineer.json` / `.csv`

核心字段示例：

```json
{
  "metadata": {
    "resume_id": "RES-20260711-dd527fee66",
    "candidate_name": "张三",
    "birth_date": "1996-03-12",
    "received_date": "2026-07-11",
    "domain": "金融开发"
  },
  "education_level": "本科",
  "graduation_year": 2018,
  "work_years": 5.0,
  "skills": ["Docker", "FastAPI", "Python", "Redis", "SQL", "风控"]
}
```

岗位匹配结果示例：

```json
{
  "candidate_name": "张三",
  "job_title": "金融后端开发工程师",
  "score": 100.0,
  "passed": true,
  "hard_constraints_passed": true
}
```

## 筛查规则

筛查分两步。

第一步是硬约束匹配，必须全部通过：

- 学历达到岗位最低要求。
- 工作年限达到岗位最低要求。
- 年龄满足岗位设置的 `min_age` / `max_age`，未设置则不检查。

第二步是软约束评分，分为基础分和语义加分两部分：

- 基础分满分 100，默认权重为必备能力/技能命中 60、岗位关键词命中 25、领域分类匹配 15（岗位 JSON 可自定义权重，按比例归一化到 100）。
- 语义加分默认上限 20 分，由 LLM 评审器依据工作/项目经历中的原文证据对岗位"加分能力"逐项打分，无证据不给分。

通过标准：硬约束全部通过，且基础分不低于 70 分。语义加分不影响是否通过，只影响最终分数排序。硬约束失败的候选人不进入软评分；未通过初筛的候选人不进入导出文件。

## MCP Server

本项目提供本地 stdio MCP server：

```powershell
python -m src.resume_agent.mcp_server
```

主要工具包括：

- `fetch_resume_metadata`
- `get_resume_json`
- `fetch_jobs`
- `match_resume_to_job`
- `match_date_to_job`

详细说明见 [MCP.md](MCP.md)。

## LangChain 结构

项目提供 LangChain 编排层：

```powershell
python -m src.resume_agent.langchain_agent.demo batch --date 2026-07-11 --job-id fintech_backend_engineer
python -m src.resume_agent.langchain_agent.demo review --resume-id RES-20260711-dd527fee66 --job-id fintech_backend_engineer
```

代码位于 `src/resume_agent/langchain_agent/`，包含 tools、chains、agent、schemas。详细说明见 [LANGCHAIN.md](LANGCHAIN.md)。

## 设计思路

本项目把简历处理拆成几层：

- 提取层：从 TXT/PDF/DOCX 中提取文本，后续可接 OCR。
- 解析层：从文本中抽取姓名、出生日期、学历、毕业年份、技能、经历和领域分类。
- 存储层：用 JSON 文件模拟岗位数据库和简历数据库，按日期和领域分类。
- 匹配层：用硬约束和软评分实现可解释筛查。
- 编排层：CLI、Streamlit、MCP、LangChain 复用同一套核心函数，避免多套逻辑不一致。

## 已知局限

- 当前字段抽取主要基于规则，复杂版式、图片扫描件和中英文混排简历需要 OCR 和 LLM 增强。
- PDF/DOCX 解析依赖 `pypdf`、`python-docx`，扫描 PDF 需要额外 OCR。
- 技能词典和领域分类词典仍是示例级，需要根据公司岗位体系扩充。
- 当前使用 JSON 文件数据库，适合 demo；生产环境建议迁移到数据库和对象存储。
- 当前没有登录鉴权、操作审计和权限隔离，生产环境需要补充。

## 未来改进

- 接入 OCR：PaddleOCR、Azure OCR 或其他云 OCR。
- 接入 LLM：使用“文本 + OCR 结果 -> 严格 JSON schema”的方式提升复杂简历解析效果。
- 增加置信度：对姓名、学历、年限、技能等字段输出抽取置信度和证据片段。
- 增加去重：按手机号、邮箱、姓名和简历 hash 识别重复投递。
- 增加 ATS 对接：导出到飞书、企业微信、邮件或 HR 系统 API。
- 增加测试：覆盖解析、入库、硬约束、软评分和导出流程。

## 参考来源

- Python 官方文档
- Streamlit 官方文档
- LangChain 官方文档
- MCP 协议公开说明

本项目代码由 AI 工具辅助生成和迭代，核心设计取向是先保证可运行、可解释、可演示，再逐步增强 OCR 和大模型能力。
