# 更新日志

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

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
