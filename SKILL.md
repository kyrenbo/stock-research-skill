---
name: stock-research
description: A股个股投研 skill——"先跑数据再下判断"的评估流水线。个股评估（轻档 9 步 15-25min / --depth deep 深档追加 6 块）为主线，行业扫描、市场热点速览并存。数据全部实时获取（baostock 主源不限流 + akshare 补充 + WebSearch 仅限事实核查），不依赖本地数据库。当用户问"分析XX股""这几个股怎么样""哪个更值得买""现在能买吗"→eval；"深度分析/尽调XX"→eval --depth deep；"短线能不能进XX"→eval --mode short；"扫一下市场/今天谁在动"→scan；"XX行业怎么看"→industry。
---

# Stock Research — A股个股投研 skill

## ⚡ Quick Reference（速查卡）

| 要做的事 | 命令/文档 |
| --- | --- |
| 取估值（PE/PB 分位） | `python data/data_fetch.py valuation <代码>` |
| 取技术面（MA/RSI/MACD） | `python data/data_fetch.py technical <代码>` |
| 取一致预期与研报 | `profitcast` / `reports` |
| 判断今天是啥日子 | `check_date`（MCP 工具或 data 层） |
| 评估个股（主线） | `pipeline/lightweight.md`（9 步）· 深档 `pipeline/deep.md` |
| 市场阶段定仓位 | `framework/regime-playbook.md` |
| 全部方法论文档索引 | `framework/INDEX.md`（由 docs/generate_index.py 生成） |
| 行业扫描 | `framework/industry-scanning.md` |
| 数据不可得时 | 标 `[数据不可得]`，**严禁编造**（见数据纪律） |

> 完整命令实测状态见 `data/data_sources.md`；数据纪律七条见下文——违反任何一条 = 分析无效。

## 定位

自包含、可移植的个股投研 skill：**数据工具层（Python，模型无关）+ 方法论框架层（Markdown）**。数据全部实时获取，不依赖任何本地数据库。

核心原则：**宏观定仓位定模式 → 中观筛赛道 → 微观选个股 → 交易执行**。市场阶段总开关见 `framework/regime-playbook.md`——阶段决定该开哪个模式、该给多少仓位，**趋势不明就空仓**。

---

## 🚨 数据纪律（强制执行，优先级高于所有分析流程）

**违反任何一条 = 分析无效。**

### 一、数据优先：先跑命令，再下判断

分析任何标的前，必须先跑 `data/data_fetch.py`：

```bash
python data/data_fetch.py valuation <代码>    # PE/PB/PS + 历史分位
python data/data_fetch.py financials <代码>   # 季度杜邦 + 毛利/净利趋势
python data/data_fetch.py klinepath <代码>    # 40日K线路径 + 涨停标记 + 换手
python data/data_fetch.py technical <代码>    # MA5/20/60 + RSI + MACD + 布林
python data/data_fetch.py technical <代码> --days 250   # 拉长回看窗口
python data/data_fetch.py profitcast <代码>   # 一致预期净利 + 机构数 + CAGR
python data/data_fetch.py reports <代码>      # 研报数量 + 评级分布 + 拥挤度
python data/data_fetch.py selftest <代码>     # 一键自测（全部命令）

# 参数透传（历史回看类）
python data/data_fetch.py kline <代码> --start 2026-01-01 --end 2026-06-30 --adjust 3
python data/data_fetch.py dragon --date 2026-06-01    # 历史龙虎榜回看
python data/data_fetch.py dragon --days 3             # 近 3 日龙虎榜跨日聚合（上榜次数/净买合计 TOP）
python data/data_fetch.py dragon --summary            # 当日榜单按标的聚合
python data/data_fetch.py north --series --days 20 --channel 深股通
```

**严禁**：跳过数据步骤直接搜分析结论；用"我觉得""大概率"替代数据。数据不可得 = 标 `[数据不可得]`，不是编造。

### 二、WebSearch 禁区与合法用途

| ❌ 禁止搜（搜不出答案） | ✅ 可以搜（找事实） |
|---|---|
| "怎么看" / "是否到位" / "还能涨吗" | 业绩预告/中报/年报公告原文 |
| "后市展望" / "操作建议" | 具体事件日期、行业数据（如能繁母猪存栏/金价） |
| "核心受益" / "概念股" / "弹性最大" | 海外宏观数据（美债/VIX/CPI） |

**纪律**：结论只能来自自己跑的数据。若 WebSearch 是唯一数据源，标注 `[WebSearch·需交叉验证]`。

### 三、分析优先级

```
板块资金流向 > K线形态（支撑/阻力/量能） > PE估值
```

- **资金流向是最硬指标**：板块持续净流出时，任何反弹都是减仓窗口，不是抄底机会。
- **PE 不是硬约束**：主升浪期间 PE 从 100x→200x 是常态。PE 只在两个位置有用：泡沫顶（反转信号）和估值底（支撑信号）。
- **财报季必须拿实际预告数据**，自己算单季环比（Q2 = H1 − Q1），验证是否加速。

### 四、板块分析必须拆到子方向

"某行业怎么样"无法回答，必须拆到子方向（如半导体 → 封测/设备/存储/材料/PCB），**每个子方向的回调幅度、量能收缩率、资金流向、反弹天数分别计算。领先反弹的子方向 = 板块见底的领先信号。**

### 五、业绩可持续性 = 股价可持续性

- 业绩超预期 ≠ 该买。关键看市场是否相信业绩**可持续**。
- 分辨季节性（Q1 弱不一定是趋势坏）与一次性（单季爆量需下季数据验证/证伪）。

### 六、客观·不许附和

用户选的方向可能有硬伤，必须指出。自己之前的结论被新数据推翻，当场纠正。该泼冷水就泼冷水。

### 七、稀缺性×全球生意×想象空间（选股第一性原理）

筛选优先级：**稀缺性 > 全球生意 > 想象空间 > 当期财务数据**。评分前先问三个问题：

1. **国内唯一且全球唯几？**（稀缺性——不是唯一就看是不是第一）
2. **能不能既做国内巨头生意又做国外巨头生意？**（全球化——只做国内天花板低一个量级）
3. **下游是不是不可逆的结构性趋势？**（想象空间——等落地就晚了）

三个全满足 = 十倍股候选；满足两个 = 弹性票；满足一个 = 稳健票。先问稀缺不稀缺、空间多大，再谈 PE 和回撤。

---

## 数据层（唯一来源）

`data/data_fetch.py` — 多源实时取数（1018 行，纯 Python，模型无关）：

| 源 | 角色 | 特性 |
|---|---|---|
| **baostock** | 主源 | T+1，不限流，稳定可靠 |
| **akshare** | 补充 | 一致预期/研报/资金流/龙虎榜，令牌桶限流 2s/次 + 重试退避 |
| **WebSearch** | ⚠️ 仅限事实核查 | 由 skill 层调用，严禁替代数据分析 |

设计原则：每函数返回标准 schema；三级降级，失败返回空 + 标"数据不可得"，**绝不抛异常中断**。实测命令状态表见 `data/data_sources.md`。

### CLI 错误契约（agent 解析用）

命令失败时 stdout 输出**第一个 JSON 文档**为统一错误负载，退出码非 0：

```json
{"error": {"code": "invalid_symbol", "message": "无法识别的股票代码: abc", "hint": "示例：600519 / sh600519 / 600519.SH（沪 6 开头，深 0/3，北 8/4）"}}
```

| code | 场景 | 处理建议 |
|---|---|---|
| `akshare_unavailable` | akshare 被封/网络/接口变更 | 升级 akshare 后重试 |
| `baostock_unavailable` | baostock 未安装/登录失败 | `pip install baostock` |
| `data_unavailable` | 多源皆失败 | 换命令或稍后重试 |
| `invalid_symbol` | 代码无法识别（rc=1 前置拦截，无网络请求） | 按 hint 修正格式 |
| `unknown_command` | 未知子命令（rc=2） | `--help` 查看 |
| `internal` | 意外异常兜底 | 带 hint 里的 issue 链接反馈 |

解析时用「首个 JSON 文档」语义（库级噪音可能跟在负载后）。

## 子命令路由

| 命令 | 用途 | 详细模块 |
|---|---|---|
| `eval <标的> [--depth deep] [--mode short]` | 统一评估流水线（主线） | `pipeline/lightweight.md` + `pipeline/deep.md` |
| `industry <行业>` | 行业评估 | `framework/industry-scanning.md` + `framework/industry-stock-discovery.md` |
| `scan` | 市场热点速览 | `data_fetch.py ztpool` / `conceptflow` / `industryflow` / `dragon` |
| `regime` | 市场阶段判定 + 模式选择（总开关） | `framework/regime-playbook.md` + `framework/market-stage.md` |

**自然语言触发**：
- "分析XX股" / "这几个股怎么样" / "现在能买吗" / "XX能不能替代YY" → **eval**
- "深度分析XX" / "尽调" → **eval --depth deep**
- "短线能不能进XX" → **eval --mode short**
- "扫一下市场" / "今天谁在动" → **scan**
- "XX行业怎么看" → **industry**
- "现在什么打法" / "该空仓吗" → **regime**

## eval 评估流水线（主线）

1. **前置闸门**：过 `framework/regime-playbook.md` 选模式定仓位上限。**个股再好也要看天，趋势不明宁可空仓。**
2. **轻档（默认，15-25min）** 9 步：画像+类型 → 行业景气 → 龙头对比+标的切换 → 业务纯度+护城河+稀缺性 → 估值+PEG+盈利质量 → 资金面 → 技术面 → 择时+仓位 → 决策（多空/置信度/风险/监测）。详见 `pipeline/lightweight.md`。
3. **深档（`--depth deep`）** 追加 6 块：财务深析 / 管理层 / 成长驱动拆解 / 可比估值+PEG / 催化剂12月清单 / 技术深化。**用于验证或推翻轻档判断**。详见 `pipeline/deep.md`。
4. **短线视角（`--mode short`）**：`framework/short-term-3signal.md`（板块40+资金30+技术20+筹码10）+ `framework/shakeout.md`（震仓识别）。

## 评估报告必须包含

- **一句话结论**：信号灯 + 操作建议 + 一句话理由
- **每步关键数据**：标来源（baostock/akshare/WebSearch）+ 可信度（A官方/B媒体/C社区）+ 数据可靠度（🟢/🟡/🔴）
- **决策表**：买不买/买哪个/何时买/换不换 + 仓位（受市场阶段闸门约束）+ 多空逻辑各3条 + 置信度1-5 + 风险证伪条件 + 监测指标
- 数据不可得的维度明确标注 `[数据不可得]`，**严禁编造**

## 输出目录约定（可按个人习惯调整，保持稳定层与快照分离）

```
output/stocks/{板块}/{标的}_{代码}/
├─ _facts.md / _facts.json          稳定层（画像/5年财务/护城河；年报才更新）
└─ snapshots/{YYYY-MM-DD}/          易变快照（每次评估，不可变）
    ├─ _评估.md        人读完整报告
    ├─ _评估.json      结构化摘要
    └─ _深研.md        深档追加（仅 --depth deep）
多股对比 → output/decisions/{日期}/组合对比_{关键词}.md
行业     → output/industries/{行业}/scans/{YYYY-MM-DD}/
```

代码格式（baostock 约定）：`sh.6XXXXX` / `sz.0XXXXX` / `sz.3XXXXX` / `bj.8XXXXX`。

## ⚠️ 免责声明

本 skill 是**研究辅助工具**，输出的一切内容仅为数据分析与方法论演示，不构成任何投资建议。评分、信号灯与仓位建议均为框架自洽性产物，市场有风险，决策需独立。

## 移植

拷贝整个 `stock-research-skill/` 目录到 `.claude/skills/` 或全局 `~/.claude/skills/`（兼容 Claude Code / 其他支持 SKILL.md 约定的 Agent 环境）。

```bash
pip install baostock akshare pandas
```

无本地数据库、无项目内模块依赖。`data_fetch.py` 是纯 Python，不依赖任何模型 SDK，任何 Agent 框架均可直接调用。

## 免责与数据源

- baostock / akshare 均为开源社区数据接口，数据可能有延迟或错误，使用前请自行核验
- 本仓库不含任何个人持仓、交易记录或未公开信息
