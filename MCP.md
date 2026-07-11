# 简历筛查 MCP 工具设计

本项目新增了一个本地 stdio MCP server 原型：

```powershell
python -m src.resume_agent.mcp_server
```

它复用现有 JSON 数据库和匹配器，不重新解析原始简历文件。智能体通过 MCP 只读取必要 metadata 或调用确定性匹配工具，可以减少上下文占用和重复 OCR/LLM 计算。

## 主要 MCP Tools

| 工具 | 用途 | 节省点 |
| --- | --- | --- |
| `list_resume_dates` | 列出简历库已有收到日期 | 避免扫描全部简历内容 |
| `fetch_resume_metadata` | 按日期/领域抓取简历 metadata | 只返回姓名、ID、学历、年限、技能等摘要，不返回 `raw_text` |
| `get_resume_json` | 按 `resume_id` 获取单份简历 JSON | 只在需要深查时读取完整 JSON |
| `fetch_jobs` | 获取岗位库列表 | 避免把岗位文件逐个塞入上下文 |
| `get_job_json` | 获取单个岗位约束 JSON | 单岗位精确读取 |
| `evaluate_resume_constraints` | 单份简历先硬约束、再软评分明细 | 可先做快速解释，不必跑批量导出 |
| `match_resume_to_job` | 单份简历与岗位完整两步匹配 | 复用确定性规则，避免模型重复推理 |
| `match_date_to_job` | 按收到日期批量匹配岗位并导出 | 批处理在本地执行，只返回结果 |
| `list_exports` | 列出已导出的筛选批次 | 避免重复生成导出文件 |

## 推荐智能体调用方式

### 1. 日期批量筛选

1. `list_resume_dates`
2. `fetch_jobs`
3. `match_date_to_job`
4. `list_exports`

### 2. 单份简历复核

1. `fetch_resume_metadata`，先用 metadata 定位候选人。
2. `evaluate_resume_constraints`，查看硬约束和软评分原因。
3. 只有需要人工复核时再调用 `get_resume_json`。

### 3. 岗位约束检查

1. `fetch_jobs`
2. `get_job_json`
3. 根据岗位 JSON 调整 `min_education`、`min_age`、`max_age`、`required_skills`、`keywords`。

## 还可能需要的 MCP 协议能力

当前最需要的是 `tools` 能力，已经覆盖本地业务动作。后续生产化可以补充：

- `resources`：把岗位库、简历 metadata 索引、导出文件暴露成只读资源，适合智能体浏览。
- `prompts`：提供固定提示词模板，例如“解释淘汰原因”“生成候选人推荐摘要”。
- `sampling`：如果 MCP host 支持，让 server 在必要时请求模型做复杂语义判断，例如项目经历与岗位能力的深度匹配。
- `roots`：限制 MCP server 只能访问当前项目目录，避免误读其他文件。

本项目为了节省计算，优先使用 `tools` 做确定性检索和匹配；OCR、LLM 解析只应在简历首次入库或人工要求重解析时触发。
