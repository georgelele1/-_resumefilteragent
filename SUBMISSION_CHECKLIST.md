# 提交检查清单

根据《简历解析Agent面试任务说明书》整理。

- [x] 完整源代码
- [x] README.md，包含项目说明、技术选型、安装运行步骤、设计思路
- [x] 示例简历解析结果输出
- [x] requirements.txt
- [x] API Key 不硬编码，使用环境变量
- [x] Streamlit demo
- [x] 可选 LangChain 结构
- [x] 可选 MCP 工具结构

## 演示建议

1. 运行 `streamlit run app.py`。
2. 展示岗位库 JSON。
3. 上传或导入示例简历。
4. 展示 `data/resumes/parsed/日期/领域/resume_id.json`。
5. 执行批量筛查，讲解硬约束和软评分。
6. 展示 `exports/` 中的 JSON/CSV 导出结果。
