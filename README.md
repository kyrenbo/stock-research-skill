# 📈 stock-research-skill

<div align="center">

[![CI](https://github.com/kyrenbo/stock-research-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/kyrenbo/stock-research-skill/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.9%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Agent Skill](https://img.shields.io/badge/Type-Agent%20Skill-purple)

**A股个股投研 Agent Skill：数据工具层 + 方法论框架层**

An [Agent Skill](https://agent-skills.dev) for A-share stock research — "run the data first, judge later" evaluation pipeline with a multi-source real-time data layer.

[核心特性](#-核心特性) · [快速开始](#-快速开始) · [评估流水线](#-评估流水线) · [English](#english)

</div>

---

## ✨ 核心特性

- **数据纪律优先**：强制"先跑数据命令，再下判断"——WebSearch 只许搜事实（公告/日期/行业数据），严禁搜"怎么看/还能涨吗"这类分析结论
- **多源实时取数**：1018 行纯 Python 数据层——baostock 主源（不限流）+ akshare 补充（令牌桶限流 + 指数退避重试），标准 schema、三级降级、绝不中断
- **评估流水线**：轻档 9 步（15-25min）→ 深档追加 6 块（`--depth deep`）→ 短线三信号视角（`--mode short`）
- **市场阶段总开关**：宏观先定仓位和模式，趋势不明宁可空仓——个股再好也要看天
- **选股第一性原理**：稀缺性 > 全球生意 > 想象空间 > 当期财务数据的三层漏斗
- **模型无关**：数据层是纯 Python，任何 Agent 框架（Claude Code / 其他支持 SKILL.md 的环境）均可直接使用

## 🚀 快速开始

### 安装为 Agent Skill

```bash
# 拷贝到项目的 skills 目录（或全局 ~/.claude/skills/）
git clone https://github.com/kyrenbo/stock-research-skill.git
cp -r stock-research-skill /path/to/your-project/.claude/skills/stock-research

# 安装数据源依赖
pip install baostock akshare pandas
```

之后对 Agent 说"分析 600519" / "这几个股怎么样" / "深度尽调XX" 即自动触发。

### 数据层独立使用（不需要 Agent）

```bash
python data/data_fetch.py valuation sh.600519   # PE/PB/PS + 历史分位
python data/data_fetch.py technical sh.600519   # MA/RSI/MACD/布林
python data/data_fetch.py profitcast sh.600519  # 机构一致预期
python data/data_fetch.py reports sh.600519     # 研报覆盖度/评级分布
python data/data_fetch.py selftest sh.600519    # 一键自测全部命令
```

完整命令清单与各数据源实测状态见 [data/data_sources.md](data/data_sources.md)。

## 🔬 评估流水线

| 模式 | 耗时 | 内容 |
|---|---|---|
| **轻档**（默认） | 15-25min | 画像 → 行业景气 → 龙头对比 → 护城河/稀缺性 → 估值+PEG+盈利质量 → 资金面 → 技术面 → 择时仓位 → 决策 |
| **深档** `--depth deep` | +20-30min | 追加：财务深析(杜邦+5年趋势) / 管理层 / 成长驱动拆解 / 可比估值 / 催化剂12月清单 / 技术深化 |
| **短线** `--mode short` | 10-15min | 板块40+资金30+技术20+筹码10 三信号评分 + 震仓识别 |

每次评估的强制前置：`framework/regime-playbook.md` 市场阶段判定 → 仓位闸门（满仓/半仓/3成/空仓）。

## 📊 数据层函数一览

| 函数 | 用途 | 数据源 |
| --- | --- | --- |
| `get_valuation(code)` | PE/PB/PS + 历史分位（5 年） | baostock |
| `get_financials(code)` | 季度财务指标 + 毛利/净利趋势 | baostock |
| `get_dupont(code)` | 杜邦分析（ROE 分解） | baostock |
| `get_kline_path(code, days)` | K 线路径 + 涨停标记 + 换手 | baostock |
| `get_technical(code)` | MA5/20/60 + RSI + MACD + 布林 | baostock |
| `get_profit_forecast(code)` | 机构一致预期净利 + CAGR | akshare |
| `get_research_reports(code)` | 研报数量 + 评级分布 + 拥挤度 | akshare |
| `get_north_flow_series(days)` | 北向资金逐日净流入序列 + 均值 | akshare |
| `get_dragon_tiger_summary(date, top)` | 龙虎榜按标的聚合（净买 TOP） | akshare |
| `get_dragon_tiger_multi_day(days, top)` | 跨日龙虎榜聚合（反复被关照的标的） | akshare |
| `get_concept_flow()` / `get_industry_flow()` | 同花顺概念/行业资金流 | akshare |
| `get_sector_flow(top)` | 板块资金流排行 | akshare |

所有函数遵循统一契约：标准 schema、三级降级、失败返回空 + 标注"数据不可得"，绝不抛异常中断调用方。各命令实测状态见 [data/data_sources.md](data/data_sources.md)。

## 💻 数据层 CLI

数据层自带完善的命令行帮助（argparse）：

```bash
python data/data_fetch.py --help          # 全部命令与说明
python data/data_fetch.py valuation -h    # 单命令参数说明
python data_fetch.py --version
```

## 🧪 开发与测试

```bash
pip install -e .[dev]
pytest        # 15+ 测试（全部不联网：纯函数/限流器/降级逻辑/引用闭环）
ruff check .
```

## 📁 仓库结构

```
SKILL.md               # skill 主指令（数据纪律 + 命令路由 + 流水线）
data/data_fetch.py     # 多源取数工具层（baostock/akshare，可独立使用）
data/data_sources.md   # 数据源实测状态表
pipeline/              # 评估流水线（轻档/深档/质检清单）
framework/             # 方法论（市场阶段/入场时机/估值维度/震仓识别/行业扫描…）
tests/                 # 不联网单元测试
```

## ⚠️ 免责声明

本项目是**研究辅助工具**，不构成任何投资建议。仓库不含任何个人持仓、交易记录或未公开信息。框架文档中的标的评分均为**匿名化历史示例**，仅用于演示打分方法。数据来自 baostock/akshare 开源社区接口，可能有延迟或错误，使用前请自行核验。市场有风险，决策需独立。

## 🔄 版本历史

当前版本 **v0.6.1**（2027-01-01）——`data/data_sources.md` 理顺：开头改为数据层实际使用的架构，并新增「数据新鲜度」一节说明哪些命令的输出带日期；未实现的同花顺官方 API 计划移到 `docs/ths-api-plan.md`。
上一版 v0.6.0「出口契约守口」（2026-12-26）——CLI 的 exit code / 错误负载 / selftest 清单全部有守口测试盯着，dispatch 入口校验收口一处。
完整历史详见 [CHANGELOG.md](CHANGELOG.md)。

## 📄 许可证

[MIT](LICENSE)

---

<a id="english"></a>
## English

**stock-research-skill** is an Agent Skill for A-share (China) stock research, built as two layers:

- **Data layer** (`data/data_fetch.py`): pure-Python, model-agnostic, multi-source real-time fetching — baostock (primary, no rate limit) + akshare (supplementary, token-bucket throttled with exponential backoff). Standard schemas, three-level degradation, never crashes the caller.
- **Methodology layer** (`pipeline/`, `framework/`): evaluation pipeline (light 9-step / deep +6 blocks / short-term 3-signal), market-stage regime gate ("when in doubt, stay in cash"), and a first-principles stock screener (scarcity > global business > imagination > current financials).

### Core discipline

Agents must run data commands before any judgment; WebSearch is restricted to facts only (filings, dates, industry data) — analysis conclusions must come from your own data runs, never from search results.

### Install

```bash
git clone https://github.com/kyrenbo/stock-research-skill.git
cp -r stock-research-skill <your-project>/.claude/skills/stock-research
pip install baostock akshare pandas
```

Then ask your agent: "analyze 600519" or "compare these stocks" — the skill triggers automatically.

**Disclaimer**: research aid only, not investment advice. All scored examples in docs are anonymized historical cases.
