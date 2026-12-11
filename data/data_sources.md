# 数据源整合方案 v2 — 同花顺API接入

> 制定：2026-06-19 / 已有 API Key / 需要补充权限

---

## 一、数据源三层架构

| 层级 | 数据源 | 可靠性 | 用途 |
|---|---|---|---|
| **L0 主力** | **同花顺 API** | ⭐⭐⭐⭐⭐ | 行情快照、实时价格、成交量 |
| **L1 稳源** | **baostock**（保留） | ⭐⭐⭐⭐ | K线/估值/财务/杜邦/行业（T+1不限流） |
| **L2 补充** | **akshare**（保留） | ⭐⭐ | 资金流/龙虎榜/北向/板块（易封/降级） |
| **L3 兜底** | **WebSearch**（保留） | ⭐⭐⭐ | 机构预测/行业新闻/海外宏观 |

---

## 二、已确认可用的同花顺 API

| 接口 | 端点 | 补充哪些 baostock 短板 | 状态 |
|---|---|---|---|
| **行情快照** | `GET /api/a-share/prices/snapshot` | 实时价格/PCT变化/成交量/换手率—**比 baostock T+1 快一天** | ✅ 已验证 |
| 财务报表 | `/api/a-share/financials/*` | 利润表/资产负债表/现金流量表—**替代 baostock 挂掉时的空缺** | ⚠ 待权限 |
| 历史K线 | `GET /api/a-share/prices/historical` | 日线序列—**技术面RSI/MACD/MA计算的原始数据** | ⚠ 待权限 |
| 标的检索 | `/api/meta/tickers` | 跨市场消歧/代码表批量获取 | 待测 |
| 指数成分股 | `/api/a-share-index` | 产业链成分股批量扫描 | 待测 |

---

## 三、每个框架的数据取数对照

| 框架 | 需要什么数据 | 当前取数 | 同花顺API可替代 |
|---|---|---|---|
| **四维绿灯** | PEG/CFO/RSI/市值 | baostock+WebSearch | ✅ 快照(市值/价格)/财务报表(CFO)/K线(RSI) |
| **v2七维** | 毛利率QoQ/CFOToNP/PE分位 | baostock | ✅ 财务报表(毛利/CFO)/估值 |
| **故事溢价** | 行业缺口/巨头认证/涨价 | WebSearch | ❌ 不变—仍需WebSearch |
| **双击六维** | CFOToNP/产品漂移/订单跳跃 | baostock+WebSearch | ✅ 财务报表补CFO |
| **产业链发现** | 板块涨跌/成分股 | WebSearch | ✅ 指数成分股扫描 |

---

## 四、调整计划

### 立即可以做（今天）

1. **快照替代baostock的realtime**—每日盘后拉一遍持仓标的的最新价格/涨跌幅
2. **RSI/技术面优先用API的K线数据**—比baostock`get_technical`更可靠
3. **CFOToNP计算**—等财务报表权限开通后用API算/替代baostock空值

### 需要权限开通后

4. **财务报表多期对比**—计算毛利率QoQ趋势/净利增速/CFOToNP
5. **指数成分股扫描**—按同花顺概念板块(先进封装/HBM/电子布等)批量取代码
6. **历史K线技术指标**—自算RSI/MACD/布林/MA/score

### 框架层面调整

7. **数据分级标注**—新增 `🟣同花顺API` 可信度标签（官方数据/最高）
8. **财务取数优先级**—API > baostock > WebSearch > [数据不可得]
9. **市场规模/行业数据**—仍在 WebSearch/不做调整

---

## 五、对现有排名的预期影响

| 改善点 | 影响 |
|---|---|
| CFOToNP 不再依赖 baostock | 之前因 baostock 挂掉而 CFO 未知的标的（部分历史受阻标的）可补全评分 |
| 技术面不再依赖 baostock | 部分 baostock 技术面缺失的标的可补全 RSI/趋势评分 |
| 实时价格 | 每天更新排名时用当天价格而非 T+1 |
| 成分股扫描 | 新产业链发现效率大幅提升 |

---

*下一步：联系平台开通财务报表+历史K线权限。开通后批量拉取所有尽调标的的缺失数据（CFO/技术面/毛利趋势）。*

---

## 六、命令实测状态（2026-12-10 全量核对，对应 data_fetch v0.5.0）

epilog「全部命令实测状态见 data_sources.md」即指本节。降级口径：主源失败自动
fallback 到补充源；全部失败返回 `[数据不可得]` 标注（绝不抛异常中断）。

| 命令 | 数据源 | 实测状态 |
|---|---|---|
| `kline` | baostock | ✅ 稳定（T+1） |
| `klinepath` | baostock | ✅ 稳定（T+1） |
| `valuation` | baostock | ✅ 稳定（T+1） |
| `financials` | baostock | ✅ 稳定（T+1） |
| `dupont` | baostock | ✅ 稳定（T+1） |
| `profile` | baostock | ✅ 稳定（T+1） |
| `peers` | baostock | ✅ 稳定（T+1） |
| `technical` | baostock | ✅ 稳定（T+1，--days 回看可调） |
| `realtime` | akshare → baostock 降级 | ⚠ akshare 常限流（降级 T+1） |
| `fundflow` | akshare | ⚠ 偶发限流（标注不可得） |
| `north` | akshare | ⚠ 偶发限流（--days/--series 可用） |
| `dragon` | akshare | ⚠ 偶发限流（--date/--days/--summary 可用） |
| `sector` | akshare | ⚠ 偶发限流 |
| `news` | akshare | ⚠ 偶发限流（降级提示 WebSearch） |
| `macro` | akshare | ⚠ 偶发限流 |
| `profitcast` | akshare | ⚠ 偶发限流 |
| `reports` | akshare | ⚠ 偶发限流 |
| `ztpool` | akshare | ✅ 交易时段稳定 |
| `ztprev` | akshare | ✅ 交易时段稳定 |
| `ztstrong` | akshare | ✅ 交易时段稳定 |
| `ztzbgc` | akshare | ✅ 交易时段稳定 |
| `ztsubnew` | akshare | ✅ 交易时段稳定 |
| `conceptflow` | 同花顺 | ✅ 稳定 |
| `industryflow` | 同花顺 | ✅ 稳定 |
| `selftest` | 全命令串联 | ✅ 一键冒烟（除 profile/realtime 外） |
