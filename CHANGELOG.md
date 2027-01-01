# 更新日志

## [Unreleased]

### 修复
- **fundflow / dragon 的错误负载补 WebSearch fallback 指引**：akshare 系失败时的降级负载此前只有 error/detail，没有替代路径（reports/sector 同款负载都有）——agent 拿到错误后不知道还能怎么继续。现补上；顺带清掉 get_fund_flow 里被丢弃的字典推导死代码（残留的半成品编辑，每次调用白跑）

### 测试
- akshare 系降级契约测试（mock _ak_call 抛错，零网络）：失败负载必须带 error/detail/fallback 三件套 + 实测状态表防漂移守口（表里登记的命令必须真实存在于 dispatch）

## [0.6.1] - 2027-01-01

文档版本，不改代码行为。

### 文档
- **`data/data_sources.md` 理顺**：此前开头 78 行是一份 2026-06 的「同花顺官方 API 接入计划」——把同花顺官方 API 写成「L0 主力、可靠性五颗星、已有 API Key」，而它**从未实现**，代码里没有它，连 API Key 的处理都没有。这份文档被 README（两处）、`SKILL.md`、CLI epilog 共四处引用，每处都说「实测状态见此」，于是 AI 顺着指引打开，最先读到的是一份不存在的架构。现在：
  - 开头是**数据层实际使用的架构**（baostock 主源 + akshare 补充 + 两个经 akshare 取同花顺数据的命令），实测状态表原样保留
  - 计划原文一字未改，移到 `docs/ths-api-plan.md`，文件名与首段都写明「未实现」
  - `conceptflow` / `industryflow` 两行的数据源标注补上「经 akshare」，避免与官方 API 混淆
- **新增「数据新鲜度」一节**：逐个命令实测（2027-01-01，`sh.600519`），说明哪些命令的输出带日期、哪些不带。结论：18 个带；`conceptflow` 与 `industryflow` 返回的是「即时」排行，数据本身不带时间戳——能看出此刻谁在流入，看不出是哪一刻的快照；`macro` 是一张清单；`dragon`、`sector` 本次未取到数据，未能判断。另注明 `kline` / `financials` / `dupont` / `peers` 输出的是表格而非 JSON，日期在表头列里。
- README 版本历史、CLI `--version`、`pyproject.toml` 同步到 0.6.1。

### 没有做的
- 没有接入同花顺官方 API。那份计划原样保留，是否推进由维护者决定。
- `fundflow` 命令在本次实测中返回「数据不可得(akshare被封/接口变更)」。这是外部数据源的状态，与本次改动无关，未处理。

## [0.6.0] - 2026-12-26

主题发布：「出口契约守口」——CLI 的真实出口（exit code、错误负载、自测清单）全部有测试盯着。

### 新增
- **CLI 出口契约守口**：吃代码命令（kline / technical）的内联代码校验此前无守口——valuation 等走统一校验有覆盖，这两条内联路径改坏了不会被发现；非法代码 rc=1 + `invalid_symbol` 负载 + hint（全程不联网），合法代码过闸进入分支（mock 数据层）。未知命令出口契约落档：argparse choices 上游拦截（rc=2 + usage 到 stderr）
- **selftest 命令清单守口**：`test_order` / `skip` 是手写清单，命令下线或改名后清单忘了同步会让自测静默跳过、全绿成假象——守口断言清单内每个名字都真实存在于 dispatch 且无重复
- **data_sources.md「命令实测状态」章节 + 守口**：24 命令全表（数据源/降级口径/实测稳定性）——epilog「全部命令实测状态见 data_sources.md」此前是悬空引用（文档只有数据源方案无逐命令状态）；守口测试 2 项（覆盖全部 dispatch 命令/epilog 引用文件存在）

### 变更
- **dispatch 入口校验收口一处**：代码前置校验从 kline / technical / _DISPATCH 三份内联重复收敛为入口一处（保持在 try 内，`InvalidSymbol` 走统一 `format_error` 出口，负载与 rc 不变）；移除 dispatch 里不可达的 `unknown_command` else 分支——argparse choices 自 argparse 化起就在上游拦截，该分支从未执行过。顺带清理误入库的 `.coverage` 本地产物（加入 .gitignore）

## [0.5.0] - 2026-12-10

主题发布：「自发现守口」——CLI --help 成为 agent 可依赖的命令自发现面。

### 新增
- **argparse --help 完善守口**：`COMMAND_DOCS` 命令描述表——`--help` 一级帮助全覆盖（此前 lambda 包装命令无 docstring，帮助退化为裸命令名，agent 按 --help 自发现无意义）；三级 fallback（显式表 → impl docstring → 裸名）+ epilog 补「命令详情 `<命令> --help`」提示 + 守口测试 3 项（全命令非裸名/COMMAND_DOCS 覆盖 dispatch/无下线命令漂移）

## [0.4.0] - 2026-12-09

## [0.4.0] - 2026-12-09

主题发布：「防腐防线与跨日聚合」——文档断链防线 + 龙虎榜跨日聚合上命令行。

### 新增
- **dragon 跨日聚合 CLI 接线**：`--days N`（近 N 日上榜次数/净买合计 TOP——impl 早有的 `get_dragon_tiger_multi_day` 首次接到命令行，缺口第三例）/ `--summary`（当日按标的聚合）/ `--top N`（输出条数）；默认行为不变（原始单日榜单），SKILL 速查卡同步新用法，4 项透传测试
- **framework 交叉引用断链检测**（CI 防线）：`generate_index.py` 生成 INDEX 外新增断链扫描——反引号引用的仓库内文档必须存在，未撰写的用「`路径.md`（待写）」显式豁免；同目录短名引用合法；断链非零退出。治理 12 处真断链（7 个待写文档显式标注）+ 8 项测试

### 修复
- multi_day 源降级路径缺 date 时 `sorted(None, str)` 崩溃——仅收集非空 date（impl 层 2 项测试当场咬出）
- INDEX 链接相对化（root 注入后绝对路径曾泄漏）+ generate_index 补 `from __future__ import annotations`（py3.9 上 PEP 604 注解即 TypeError）

### 版本
- 版本号统一 0.4.0：pyproject 曾停在 0.2.0（v0.3.0 发版漏升）、CLI `--version` 曾为 0.3.0——两处同步 + 一致性守口

## [0.3.0] - 2026-12-08

主题发布：「分析增强」——数据纪律防线 + 错误契约 + 参数透传（本段为补记，当时漏建）。

### 新增
- **成分股龙虎榜跨日统计**：`get_dragon_tiger_multi_day` / `get_dragon_tiger_summary` 与 `_aggregate_lhb_*` 纯函数聚合（按 code 合并计数、净买合计、字符串数值容错）
- **technical `--days` 透传**：技术面回看窗口可调（默认 120 交易日）——impl 早支持、dispatch 未透传的同类缺口第二例
- **SKILL 命令表漂移防线**（CI 测试）：速查卡引用的命令必须真实存在于 dispatch——文档说有、代码没有 = agent 按文档调用必失败，CI 直接拦截
- **CLI 参数透传**：kline `--start/--end/--adjust`（历史区间+复权）、dragon `--date`（历史龙虎榜回看）、north `--days/--channel/--series`（北向序列）——impl 签名早已支持，此前 dispatch 只透传 symbol 导致历史回看形同虚设
- **CLI 错误契约统一**：`{"error": {code, message, hint}}` 负载（6 种 code 各配可操作提示）+ 退出码契约（业务失败 rc=1、用法错误 rc=2）——裸 traceback 清零，agent 可编程解析（SKILL.md 已载契约表）
- **InvalidSymbol 异常 + 入口前置校验**：吃代码的 13 个命令坏代码无网络请求即拦截；market 级/名字级命令正确豁免
- CI 加入 pytest-cov 覆盖率报告（数据层纯逻辑与降级路径覆盖可视化）
- SKILL.md 顶部 quick reference 速查卡
- **framework 方法论索引**：INDEX.md + docs/generate_index.py 生成脚本（新文档自动纳入索引校验）

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [0.2.0] - 2026-12-04

主题发布：「数据层增强」。

### 新增
- **get_dragon_tiger_summary**：龙虎榜按标的聚合（上榜次数 + 净买额合计 TOP，容错取列、排除占比列）
- **get_north_flow_series**：北向资金逐日净流入序列（升序 + 区间均值，缺失项标 None）
- README 新增「数据层函数一览表」（11 个函数 × 用途 × 数据源）

[0.2.0]: https://github.com/kyrenbo/stock-research-skill/compare/v0.1.0...v0.2.0

## [0.1.0] - 2026-12-02

首个开源版本。

### 新增
- 数据工具层 `data/data_fetch.py`：baostock 主源 + akshare 补充（令牌桶限流 + 指数退避重试），标准 schema、三级降级
- 评估流水线：轻档 9 步 / 深档 6 块 / 短线三信号
- 方法论框架：市场阶段判定、入场时机、估值维度、震仓识别、行业扫描与标的发现、故事溢价评分
- 15+ 不联网单元测试（纯函数 / 限流器 / 降级逻辑 / SKILL.md 引用闭环校验）
- GitHub Actions CI：Ubuntu/Windows × Python 3.9-3.13

### 修复（自内部版本继承后）
- 修复 `time` 模块被 `datetime.time` 遮蔽导致 akshare 令牌桶限流必然抛 `AttributeError` 的问题

### 说明
- 方法论文档中的标的评分示例均已匿名化（标的甲/乙/丙…），仅用于演示打分方法
- 仓库不含任何个人持仓、交易记录或未公开信息
