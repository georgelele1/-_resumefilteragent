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
10. 原件追溯：上传的 PDF/DOCX/图片等原始文件与解析 JSON 同时保存，并通过 `resume_id`、归档路径和 SHA-256 哈希建立关联。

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

### OCR 使用方式

扫描 PDF 和 PNG/JPG/WebP 图片使用 OpenAI 视觉 OCR。先设置 `OPENAI_API_KEY`，然后在“简历入库”页面选择 OCR 模式：

- `智能体自动选择`：先探测文档，再由文档路由 Agent 选择本地提取或视觉 OCR。
- `规则自动选择`：文本型 PDF 使用本地解析，文本过少或乱码比例较高时自动调用视觉 OCR；推荐日常使用。
- `始终使用视觉模型`：PDF 和图片始终执行视觉 OCR，适合扫描件或复杂多栏简历。
- `关闭`：只运行本地提取；图片简历无法入库。

OCR 模型由 `OCR_MODEL` 配置，默认每份 PDF 最多处理 20 页、单张图片最多 2000 万像素，可通过 `OCR_MAX_PAGES` 和 `OCR_MAX_IMAGE_PIXELS` 调整。入库结果会显示实际提取方式和降级警告；单个文件失败不会中断同批其他文件。

## 示例解析结果

示例简历：`samples/resume_zhang_san.txt`

解析 JSON：`samples/output/parsed_resume_zhang_san.json`（运行时数据库位于 `data/resumes/parsed/`，该目录不随仓库提交）

匹配导出示例：`samples/output/matches_2026-07-11_fintech_backend_engineer.json` / `.csv`

每次入库都会保留原始文件，而不只保存 JSON。原件归档到 `data/resumes/raw/YYYY-MM-DD/resume_id.ext`，解析 JSON 的 `metadata` 同时记录 `original_filename`、`source_file`、`source_sha256`、`source_size_bytes`、`source_mime_type`、`extraction_method` 和 `archived_at`。读取原件时会重新核验 SHA-256；哈希不一致则拒绝继续使用，从而保证解析结果能够追溯到确定的原始版本。

## 验证 Harness

项目提供不依赖 pytest 的回归验证 harness。默认使用 Golden JSON 离线核验字段，不调用模型：

```powershell
python evals\run_harness.py
```

需要验证 OCR 时必须显式启用，并设置单案例和整批 token 预算：

```powershell
python evals\run_harness.py --mode auto --max-case-tokens 1200 --max-total-tokens 3000
```

Harness 会核验姓名、出生日期、领域、学历、毕业年份、工作年限和技能，生成 `evals/reports/latest.json` 报告。超过预算的案例会跳过或终止；视觉 OCR 另受 `OCR_MAX_OUTPUT_TOKENS` 单页输出限制。详细说明见 [evals/README.md](evals/README.md)。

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

- 提取层：从 TXT/PDF/DOCX 中提取文本，并对扫描 PDF 和图片执行视觉 OCR。
- 解析层：从文本中抽取姓名、出生日期、学历、毕业年份、技能、经历和领域分类。
- 存储层：用 JSON 文件模拟岗位数据库和简历数据库，按日期和领域分类。
- 匹配层：用硬约束和软评分实现可解释筛查。
- 编排层：CLI、Streamlit、MCP、LangChain 复用同一套核心函数，避免多套逻辑不一致。

## 已知局限

- 当前字段抽取主要基于规则；复杂版式和中英文混排简历虽然可使用视觉 OCR，但识别结果仍受图片清晰度和模型能力影响。
- PDF/DOCX 本地解析依赖 `pdfplumber`、`python-docx` 或 Pandoc；扫描 PDF 和图片 OCR 需要设置 `OPENAI_API_KEY`。
- 技能词典和领域分类词典仍是示例级，需要根据公司岗位体系扩充。
- 当前使用 JSON 文件数据库，缺少事务、唯一约束和并发控制，只适合单机 demo；多人使用时可能发生覆盖或数据不一致。
- 当前没有登录鉴权、角色权限、数据范围隔离和操作审计，不应直接部署到公网或存放正式候选人数据。
- 简历原文、解析结果和导出文件目前以本地明文保存，尚未实现字段加密、默认脱敏、数据保留期限和完整删除流程。
- 上传文件仍需补充文件名规范化、MIME/文件头校验、大小和页数限制，以及解析进程的超时和资源隔离。
- CSV 导出、岗位 ID 和简历 ID 等输入还需要进一步进行安全校验，防止公式注入和非预期路径访问。
- 大模型增强功能可能向模型服务发送简历正文，正式使用前需要完成候选人告知、隐私政策和数据合规评估。
- 当前缺少完整的自动化测试、依赖锁定、漏洞扫描和生产环境监控。

## 未来开发与改进方向

未来开发遵循“先安全与数据治理，再数据库和工程化，最后增强智能能力”的顺序。

### 1. 权限控制与个人信息保护

- 增加统一登录和基于角色的访问控制，至少区分管理员、招聘人员和面试官。
- 在服务端执行权限校验，并按部门、岗位和负责人限制候选人数据范围；MCP 工具采用相同的身份验证和授权规则。
- 默认展示脱敏信息，对姓名、电话、邮箱、出生日期、地址和原始附件设置独立的敏感数据查看权限。
- 记录登录、查看原文、导出、修改岗位、评分和删除等审计日志，普通业务用户不能修改审计记录。
- 建立数据保留与删除策略，支持候选人数据到期清理，并同步删除数据库记录、原始附件、缓存和导出文件。
- 使用服务端密钥管理，不在代码、仓库或共享进程环境中保存用户输入的 API Key。

### 2. PostgreSQL 与附件存储

- 抽象统一 Repository 存储接口，将当前 JSON 文件实现替换为 PostgreSQL 实现，解析、匹配和 Agent 层保持复用。
- 将用户、岗位、候选人、简历版本、结构化解析结果、匹配结果、评分明细和审计日志存入 PostgreSQL。
- 对常用查询字段采用结构化列，对变化较快的文档结构和模型结果保留 JSONB，并建立必要索引和唯一约束。
- 使用数据库事务保证简历入库、匹配、删除等多步骤操作的一致性；按需要启用 PostgreSQL Row-Level Security。
- 原始 PDF、DOCX 和图片存入私有对象存储或受控文件目录，数据库仅保存对象键、哈希、MIME 和大小，不直接保存大文件。
- 提供现有 JSON 数据到 PostgreSQL 的迁移、校验和回滚工具，并在正式切换前进行影子读取或双写验证。
- 数据库连接强制 TLS，应用使用最小权限账号，同时建立加密备份和恢复演练机制。

### 3. 上传与运行安全

- 为上传文件生成服务端文件名，校验扩展名、MIME、文件头、文件大小、页数和压缩包膨胀风险。
- 将 PDF、图片和 DOCX 解析放入受限的独立进程，设置超时、内存和 CPU 限制。
- 使用标准 CSV 库生成导出文件，并对可能触发 Excel 公式执行的单元格进行转义。
- 对岗位 ID、简历 ID、日期和所有文件路径参数采用白名单格式校验和安全路径解析。
- 增加速率限制、异常访问告警、结构化日志和健康检查，生产服务仅通过 HTTPS、内网或 VPN 暴露。

### 4. 解析、匹配与业务能力

- 增加 PaddleOCR、Azure OCR 等可插拔 OCR 后端，支持私有化或离线识别；当前已实现 OpenAI 视觉 OCR。
- 接入 LLM：使用“文本 + OCR 结果 -> 严格 JSON schema”的方式提升复杂简历解析效果。
- 增加置信度：对姓名、学历、年限、技能等字段输出抽取置信度和证据片段。
- 增加去重：按手机号、邮箱、姓名和简历 hash 识别重复投递。
- 增加 ATS 对接：导出到飞书、企业微信、邮件或 HR 系统 API。
- 对年龄等可能产生招聘歧视风险的筛选条件增加合规开关、提示和审批机制。

### 5. 测试与交付

- 增加单元测试、集成测试和端到端测试，覆盖解析、入库、权限、硬约束、软评分、导出、迁移和删除流程。
- 锁定依赖版本并接入静态检查、依赖漏洞扫描、密钥扫描和上传恶意样本测试。
- 建立开发、测试和生产环境隔离，测试环境只使用合成或脱敏简历。
- 增加容器化部署、数据库迁移、持续集成、监控告警和灾难恢复文档。

## 参考来源

- Python 官方文档
- Streamlit 官方文档
- LangChain 官方文档
- MCP 协议公开说明

本项目代码由 AI 工具辅助生成和迭代，核心设计取向是先保证可运行、可解释、可演示，再逐步增强 OCR 和大模型能力。
