# 数据源与命令实测状态

本文件描述**数据层现在实际使用的数据源**，以及每个命令的实测状态。

> 同花顺**官方** API 的接入是另一回事：那是一份 2026 年 6 月的计划，**没有实现**，代码里没有它。
> 计划原文移到了 [`docs/ths-api-plan.md`](../docs/ths-api-plan.md)，留作将来参考。

## 数据源架构

| 数据源 | 角色 | 说明 |
|---|---|---|
| **baostock** | 主源 | 行情、估值、财务、杜邦、行业。不限流，数据为 T+1（收盘后更新） |
| **akshare** | 补充 | 资金流、龙虎榜、北向、板块、一致预期、研报、涨停池等。常限流，带令牌桶与退避重试 |
| 同花顺（经 akshare） | 两个命令 | `conceptflow`（概念板块资金流）与 `industryflow`（行业板块资金流）。**通过 akshare 间接获取，不需要 API Key**，与上面的官方 API 计划无关 |

降级口径：主源失败自动 fallback 到补充源；全部失败返回 `[数据不可得]` 标注，绝不抛异常中断。

## 数据新鲜度：哪些输出能看出是哪天的

**数据不是实时的。** baostock 为 T+1，akshare 的部分接口盘中可用。AI 下判断前，先看输出里的日期。

2027-01-01 逐个命令实测（贵州茅台 `sh.600519`）的结果：

| 情况 | 命令 |
|---|---|
| 输出里带日期 | `kline`、`klinepath`、`valuation`、`profile`、`technical`、`realtime`、`financials`、`dupont`、`peers`、`profitcast`、`reports`、`north`、`news`、`ztpool`、`ztprev`、`ztzbgc`、`ztstrong`、`ztsubnew` |
| **输出里没有日期** | `conceptflow`、`industryflow` |
| 输出不是带时间的数据 | `macro`（一张核对清单） |
| 本次未取到数据，未能判断 | `dragon`、`sector` |

两个资金流命令返回的是**「即时」排行**（`indicator` 字段），数据本身不带时间戳：能看出此刻谁在流入，看不出这是哪一刻的快照。收盘后调用时，拿到的是当天收盘的排行。要用它们判断「今天资金去了哪」可以；要和某一天的历史行情对齐，不行。

说明：`kline`、`financials`、`dupont`、`peers` 的输出是表格而不是 JSON，日期在表头列里（`date`、`statDate`、`year`/`quarter`）。

## 命令实测状态（2026-12-10 全量核对，对应 data_fetch v0.5.0）

epilog「全部命令实测状态见 data_sources.md」即指本节。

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
| `fundflow` | akshare | ⚠ 偶发限流（2027-01-02 实测：akshare 拒连 RemoteDisconnected，降级负载正常并带 WebSearch 指引） |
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
| `conceptflow` | 同花顺（经 akshare） | ✅ 稳定 |
| `industryflow` | 同花顺（经 akshare） | ✅ 稳定 |
| `selftest` | 全命令串联 | ✅ 一键冒烟（除 profile/realtime 外） |
