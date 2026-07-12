# 简历筛查智能体设计

## 目标

帮助 HR 对收到的简历做快速初筛核验：

- 提取简历核心信息，生成标准 JSON。
- 使用文本解析和 OCR 结果做双通道核验。
- 按收到日期和领域分类自动归档。
- 将简历与岗位要求批量匹配，硬约束通过后按评分排序并返回招聘人数对应的 Top N 候选人。

## 数据库设计

当前原型使用文件型 JSON 数据库，后续可以平滑迁移到 SQLite、PostgreSQL、MongoDB 或对象存储。

### 岗位数据库

路径：`data/jobs/*.json`

每个岗位一个 JSON 文件，包含：

- `job_id`：岗位唯一 ID。
- `title`：岗位名称。
- `domain`：岗位领域分类，例如金融开发、后端开发、数据分析。
- `min_education`：最低学历要求。
- `min_work_years`：最低工作年限。
- `min_age` / `max_age`：年龄硬约束，可选。
- `required_skills`：必备技能。
- `preferred_skills`：加分技能。
- `keywords`：岗位关键词。
- `weights`：评分权重。

### 简历数据库

原始简历路径：`data/resumes/raw/YYYY-MM-DD/resume_id.ext`

解析 JSON 路径：`data/resumes/parsed/YYYY-MM-DD/领域/resume_id.json`

每份简历一个 JSON 文件，metadata 固定包含：

- `resume_id`：自动生成 ID。
- `candidate_name`：姓名。
- `birth_date`：出生年月日。
- `received_date`：收到日期。
- `domain`：自动领域分类。
- `source_file`：原始简历归档路径。

结构化正文包含：

- `education_level`：最高学历。
- `graduation_year`：毕业年份。
- `work_years`：工作年限。
- `skills`：技能列表。
- `experiences`：工作/项目经历摘要。
- `raw_text`：解析出的原文文本，供复核和二次匹配使用。

## 智能体流程

```mermaid
flowchart TD
  A["HR上传简历"] --> B["文本解析 PDF/DOCX/TXT"]
  A --> C["OCR识别扫描件或图片"]
  B --> D["字段抽取与标准化"]
  C --> D
  D --> E["生成resume_id和metadata"]
  E --> F["自动领域分类"]
  F --> G["按日期/领域写入简历数据库"]
  H["岗位数据库"] --> I["指定日期批量匹配"]
  G --> I
  I --> J["硬约束检查: 学历/年龄/年限"]
  J --> K{"硬约束全部通过"}
  K -->|否| M["淘汰但保留入库记录"]
  K -->|是| N["软约束评分: 能力/技能/关键词/领域"]
  N --> O["按总分降序排列"]
  O --> L["按招聘人数导出 Top N 候选人 JSON/CSV"]
```

## 匹配评分

筛查分为两步。

第一步是硬约束匹配，必须全部通过：

- 学历达到岗位最低要求。
- 工作年限达到岗位最低要求。
- 年龄满足岗位设置的 `min_age` / `max_age`，未设置则不检查。

第二步是软约束评分，默认满分 100 分：

- 必备能力/技能命中比例：50 分。
- 加分能力/技能命中比例：20 分。
- 岗位关键词命中比例：20 分。
- 领域分类匹配：10 分。

硬约束失败的候选人不进入软评分。硬约束通过者按总分排序，系统根据招聘人数导出 Top N；原始简历和解析 JSON 均保留，便于以后复查。

## 真实生产化建议

- OCR 层：接 PaddleOCR、Azure OCR、Google Vision 或本地 OCR 服务。
- LLM 层：把文本解析和 OCR 文本一起送入模型，要求输出严格 JSON，并对关键字段做一致性校验。
- 存储层：简历原文件进入对象存储，metadata 进入关系型数据库，解析 JSON 进入文档数据库或 JSONB 字段。
- 审计层：保留每次评分的命中项、扣分原因、模型版本和规则版本。
- 联机导出：将 `exports/` 输出接入 ATS、企业微信、飞书、邮件或 HR 系统 API。
