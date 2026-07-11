# LangChain 结构

本项目现在有三层执行入口：

- 核心业务层：`src/resume_agent/parser.py`、`matcher.py`、`storage.py`
- MCP/工具层：`src/resume_agent/mcp_tools.py`
- LangChain 编排层：`src/resume_agent/langchain_agent/`

LangChain 层不重复实现 OCR、解析、入库、匹配逻辑，只把已有能力包装成 tools/chains/agent。

## 目录

```text
src/resume_agent/langchain_agent/
  schemas.py   # LangChain tool 参数 schema
  tools.py     # StructuredTool 工具集合
  chains.py    # 无 LLM 的确定性 Runnable chain
  agent.py     # 可接 LLM 的 tool-calling agent
  demo.py      # 命令行 demo
```

## 推荐运行方式

### 1. 不调用大模型的确定性 chain

按日期批量筛查：

```powershell
python -m src.resume_agent.langchain_agent.demo batch --date 2026-07-11 --job-id fintech_backend_engineer
```

单份简历复核：

```powershell
python -m src.resume_agent.langchain_agent.demo review --resume-id RES-20260711-dd527fee66 --job-id fintech_backend_engineer
```

这种方式最快，适合生产主流程，因为硬约束和软评分都是确定性规则。

### 2. 接入 LLM 的 Agent

在业务代码中创建模型后传入：

```python
from langchain_openai import ChatOpenAI
from src.resume_agent.langchain_agent import create_resume_screening_agent

llm = ChatOpenAI(model="gpt-5.5", temperature=0)
agent = create_resume_screening_agent(llm)
result = agent.invoke({
    "input": "筛查 2026-07-11 收到的简历，匹配 fintech_backend_engineer 岗位"
})
```

Agent 会调用工具完成检索和匹配，模型主要负责理解自然语言和解释结果。

## 工具设计

LangChain tools 与 MCP tools 保持一致：

- `list_resume_dates`
- `fetch_resume_metadata`
- `get_resume_json`
- `fetch_jobs`
- `get_job_json`
- `evaluate_resume_constraints`
- `match_resume_to_job`
- `match_date_to_job`
- `list_exports`

## 为什么这样节省计算

- 批量筛查使用 deterministic chain，不需要 LLM 逐份判断。
- 先查 metadata，不把 `raw_text` 全量塞进上下文。
- 只有人工复核或生成解释时才读取单份完整 JSON。
- MCP tools 和 LangChain tools 共用同一套函数，避免两套逻辑造成重复计算和结果不一致。
