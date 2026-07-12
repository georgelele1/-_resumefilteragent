# 验证 Harness

默认运行离线回归，不调用模型：

```powershell
python evals\run_harness.py
```

显式验证自动 OCR 路由：

```powershell
python evals\run_harness.py --mode auto --max-total-tokens 3000 --max-case-tokens 1200
```

`--max-case-tokens` 控制单案例预算，`--max-total-tokens` 控制整批预算。运行前根据文本长度或文件大小预估；模型返回 usage 时按实际 token 计费。超过预算的案例会被跳过，整批超限会停止并返回失败。视觉 OCR 还受 `OCR_MAX_OUTPUT_TOKENS` 的单页输出硬限制。

新增案例时，把源文件和人工确认的 Golden JSON 放入项目，并在 `evals/cases.json` 登记。报告默认写入 `evals/reports/latest.json`。
