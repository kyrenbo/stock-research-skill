# AGENTS.md

供 AI 编码助手（Claude Code / Codex / Cursor / Qoder 等）了解本仓库约定。

## 项目速览

- **这是什么**：A股个股投研 Agent Skill——SKILL.md 方法论框架 + Python 数据工具层（baostock/akshare 多源取数）
- **测试**：`pytest tests/ -q`（24 用例，全部**不联网**——数据函数只测降级路径与纯逻辑）
- **检查**：`ruff check .`

## 核心约定

1. **数据纪律是本 skill 的灵魂**：SKILL.md 里的「数据纪律」章节优先级高于一切；WebSearch 只许搜事实，禁止搜分析结论——改动 SKILL.md 时不得削弱该章节
2. **data_fetch.py 契约**：每函数标准 schema、三级降级、失败返回空 + "数据不可得"、**绝不抛异常中断**调用方；宽 except 是设计的一部分（ruff 已豁免 BLE001）
3. `data/` 不是 Python 包：测试统一用 `sys.path` 注入 + `import data_fetch`（勿用 `from data import ...`——CI 已踩过坑，见 PR #2）
4. **方法论文档中的人名/标的必须匿名化**（标的甲/乙/丙），历史案例标注"仅作方法演示"
5. SKILL.md 引用的文件必须真实存在（tests 有引用闭环校验）

## 敏感边界

仓库不含任何个人持仓、交易记录、未公开信息；私有版 research skill（本地）与本开源版的差异不要在公开 Issue 里讨论。

提交信息：中文，`feat:/fix:/docs:` 前缀。一切改动走分支 + PR。CI：Ubuntu/Windows × Py3.9-3.13（3.9 仅 Windows）。
