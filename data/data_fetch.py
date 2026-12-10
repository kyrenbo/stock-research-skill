#!/usr/bin/env python3
"""
data_fetch.py — 统一投研数据层（多源实时取数，不落库）

源策略（实测 2026-06-15）：
  baostock (T+1, 不限流) → 主源：日K线/估值/财务指标/杜邦/行业分类   [稳定可靠]
  akshare   (限流+重试)   → 补充：实时行情/资金流/龙虎榜/北向/板块/新闻 [易封,失败降级]
  WebSearch             → 兜底：海外宏观/行业新闻 (由 skill 层调用,本脚本不直接做)

设计原则：
  1. 每函数返回标准 schema (pd.DataFrame / dict)，列名固定，便于流水线消费
  2. 三级降级：主源→备源→空+标注 "数据不可得"，绝不抛异常中断调用方
  3. baostock 模块级单次登录；akshare 模块级令牌桶限流(2s/次) + 重试退避3次
  4. 纯函数无持久状态，适合被 skill 反复调用

命令行自测：
  python data_fetch.py selftest [代码]      # 跑所有函数自测(默认 600519)
  python data_fetch.py profile 600519
  python data_fetch.py valuation 600519
  python data_fetch.py technical 600519
  python data_fetch.py financials 600519
  python data_fetch.py realtime 600519
  python data_fetch.py fundflow 600519
  python data_fetch.py peers 600519
  python data_fetch.py profitcast 600519    # 机构一致预期(前瞻净利/EPS)
  python data_fetch.py reports 600519        # 研报覆盖度/评级/目标价/预期方向
"""

import argparse
import json
import math
import re
import sys
import threading
import time
from datetime import datetime, timedelta

import pandas as pd

try:
    import baostock as bs
except Exception:
    bs = None

try:
    import akshare as ak
except Exception:
    ak = None


# ============================================================
# 异常定义
# ============================================================

class DataUnavailable(Exception):
    """所有数据源均失败，数据不可得"""


class AkshareUnavailable(DataUnavailable):
    """akshare 调用失败（被封/网络/接口变更）"""


class InvalidSymbol(ValueError):
    """股票代码无法识别（非 6/0/3/8/4 开头或不含数字）"""


# ============================================================
# 统一错误负载（供 agent/脚本解析的机器可读契约）
# 形如 {"error": {"code": ..., "message": ..., "hint": ...}}
# ============================================================

_ERROR_HINTS = {
    'akshare_unavailable': '检查网络/是否被封；或 pip install --upgrade akshare 后重试',
    'baostock_unavailable': 'pip install baostock 后重试（估值/财务/季频数据依赖它）',
    'data_unavailable': '该数据当前无来源可用；可换命令或稍后重试',
    'invalid_symbol': '示例：600519 / sh600519 / 600519.SH（沪 6 开头，深 0/3，北 8/4）',
    'unknown_command': '运行 python data_fetch.py --help 查看全部子命令',
    'internal': '请附上重试步骤提 issue：https://github.com/kyrenbo/stock-research-skill/issues',
}


def error_payload(code, message, hint=None):
    """构造统一错误负载：{"error": {code, message, hint}}"""
    return {'error': {
        'code': code,
        'message': str(message),
        'hint': hint or _ERROR_HINTS.get(code, ''),
    }}


def format_error(exc):
    """异常 → 统一错误负载（类型→code 映射收口在一处）"""
    if isinstance(exc, AkshareUnavailable):
        return error_payload('akshare_unavailable', exc)
    if isinstance(exc, InvalidSymbol):
        return error_payload('invalid_symbol', exc)
    if isinstance(exc, DataUnavailable):
        msg = str(exc)
        code = 'baostock_unavailable' if 'baostock' in msg else 'data_unavailable'
        return error_payload(code, msg)
    if isinstance(exc, ValueError):
        return error_payload('invalid_symbol', exc)
    return error_payload('internal', f'{type(exc).__name__}: {exc}')


# ============================================================
# 工具函数
# ============================================================

def _digits(symbol):
    """从任意格式提取纯数字代码：sh600519 / 600519.SH / 600519 → 600519"""
    return re.sub(r'[^0-9]', '', str(symbol))


def to_bs_code(symbol):
    """转 baostock 代码格式：600519 → sh.600519。返回 None 表示无法识别。"""
    s = _digits(symbol)
    if not s:
        return None
    if s.startswith('6'):
        return 'sh.' + s          # 沪市主板
    elif s.startswith(('0', '3')):
        return 'sz.' + s          # 深市主板/创业板
    elif s.startswith(('8', '4')):
        return 'bj.' + s          # 北交所(baostock 支持有限)
    return None


def safe_float(v):
    """安全转 float，空/异常/NaN → None"""
    try:
        if v is None or v == '':
            return None
        f = float(v)
        return f if not math.isnan(f) else None
    except (ValueError, TypeError):
        return None


def r2(v):
    return round(v, 2) if v is not None and not (isinstance(v, float) and math.isnan(v)) else None


def today_date():
    return datetime.now().date()


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def recent_quarters(n):
    """最近 n 个已完成季度 (year, quarter)，从当前往回。quarter∈{1,2,3,4}"""
    today = today_date()
    # 当前已披露完成的最近季度：month<=3→去年Q4, 4-6→Q1, 7-9→Q2, 10-12→Q3
    qmap = {1: 4, 2: 4, 3: 4, 4: 1, 5: 1, 6: 1, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3}
    cy = today.year if today.month > 3 else today.year - 1
    cq = qmap[today.month]
    out = []
    y, q = cy, cq
    while len(out) < n:
        out.append((y, q))
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return out


# ============================================================
# baostock 连接管理（模块级单次登录，线程安全）
# ============================================================

_bs_lock = threading.Lock()
_bs_ready = False


def bs_ensure_login():
    global _bs_ready
    if bs is None:
        raise DataUnavailable("baostock 未安装，请 pip install baostock")
    with _bs_lock:
        if not _bs_ready:
            lg = bs.login()
            if getattr(lg, 'error_code', '1') == '0':
                _bs_ready = True
            else:
                raise DataUnavailable(f"baostock 登录失败: {getattr(lg, 'error_msg', '?')}")
    return True


def bs_logout():
    global _bs_ready
    with _bs_lock:
        if _bs_ready and bs is not None:
            try:
                bs.logout()
            except Exception:
                pass
            _bs_ready = False


def _rs_to_df(rs):
    """baostock ResultData → DataFrame"""
    if rs is None:
        return pd.DataFrame()
    rows = []
    while (rs.error_code == '0') & rs.next():
        rows.append(rs.get_row_data())
    if not rows:
        return pd.DataFrame(columns=rs.fields)
    return pd.DataFrame(rows, columns=rs.fields)


# ============================================================
# akshare 限流 + 重试
# ============================================================

class _TokenBucket:
    """简易限流：固定间隔，模块级共享，防 akshare 封禁"""

    def __init__(self, interval=2.0):
        self.interval = interval
        self._lock = threading.Lock()
        self._last = 0.0

    def acquire(self):
        with self._lock:
            now = time.monotonic()
            wait = self.interval - (now - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()


_ak_bucket = _TokenBucket(interval=2.0)   # akshare 默认 2s/次


def _ak_call(func, *args, **kwargs):
    """akshare 调用包装：限流 + 指数退避重试3次。全失败抛 AkshareUnavailable"""
    if ak is None:
        raise AkshareUnavailable("akshare 未安装")
    last_err = None
    for attempt in range(3):
        try:
            _ak_bucket.acquire()
            return func(*args, **kwargs)
        except Exception as e:
            last_err = e
            time.sleep(1.5 ** attempt)   # 1s / 1.5s / 2.25s
    raise AkshareUnavailable(str(last_err))


# ============================================================
# 取数函数 — baostock 主源（稳定）
# ============================================================

_KLINE_FIELDS = "date,open,high,low,close,volume,amount,peTTM,pbMRQ,psTTM,turn"


def get_kline(symbol, start_date=None, end_date=None, adjustflag="2"):
    """日K线（前复权）。返回 DataFrame[date,open,high,low,close,volume,amount,peTTM,pbMRQ,psTTM,turn]

    adjustflag: '1'后复权 '2'前复权 '3'不复权
    """
    bs_ensure_login()
    code = to_bs_code(symbol)
    if not code:
        return pd.DataFrame()
    end_date = end_date or today_str()
    if start_date is None:
        start_date = (today_date() - timedelta(days=400)).isoformat()
    rs = bs.query_history_k_data_plus(
        code, _KLINE_FIELDS,
        start_date=start_date, end_date=end_date,
        frequency="d", adjustflag=adjustflag,
    )
    df = _rs_to_df(rs)
    if df.empty:
        return df
    for c in ["open", "high", "low", "close", "volume", "amount", "peTTM", "pbMRQ", "psTTM", "turn"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def get_kline_path(symbol, days=40):
    """近 days 日K线路径（读走势用）：日期/收盘/涨跌%/换手 + 涨停跌停标记 + 区间统计。
    用于择时/买点：看底部→启动(涨停放量)→整理(横盘缩量)→突破，找真实支撑阻力(前平台/前高低)。返回 dict"""
    df = get_kline(symbol)
    if df is None or df.empty:
        return {"code": symbol, "error": "数据不可得(baostock)"}
    df = df.tail(days).copy()
    df["pct"] = df["close"].pct_change() * 100
    rows = []
    for _, r in df.iterrows():
        p = safe_float(r.get("pct"))
        flag = ""
        if p is not None:
            if p >= 9.8: flag = "涨停"
            elif p <= -9.8: flag = "跌停"
            elif p <= -5: flag = "大跌"
            elif p >= 5: flag = "大涨"
        rows.append({"date": r.get("date"), "close": r2(safe_float(r.get("close"))),
                     "pct": r2(p), "turn": r2(safe_float(r.get("turn"))), "flag": flag})
    closes = df["close"].dropna()
    if closes.empty:
        return {"code": symbol, "error": "无收盘数据"}
    hi = float(closes.max()); lo = float(closes.min()); cur = float(closes.iloc[-1])
    stats = {
        "区间高": r2(hi), "区间低": r2(lo), "当前": r2(cur),
        "距区间高%": r2((cur / hi - 1) * 100) if hi else None,
        "距区间低%": r2((cur / lo - 1) * 100) if lo else None,
        "近5日%": r2((cur / float(closes.iloc[-6]) - 1) * 100) if len(closes) >= 6 else None,
        "近10日%": r2((cur / float(closes.iloc[-11]) - 1) * 100) if len(closes) >= 11 else None,
    }
    return {"code": symbol, "days": len(rows), "path": rows, "stats": stats,
            "note": "读法:底部→启动(涨停/放量)→整理(横盘缩量,即回踩)→突破;支撑=前整理平台/前低,阻力=前高;趋势启动股顺势不等深回踩"}


def get_valuation(symbol, years=5):
    """PE/PB/PS 当前值 + 历史分位。返回 dict

    分位 = 当前值在过去 years 年序列中的百分位(0=最便宜,100=最贵)
    """
    start = (today_date() - timedelta(days=int(365 * years))).isoformat()
    df = get_kline(symbol, start_date=start)
    if df.empty:
        return {"code": symbol, "error": "数据不可得"}

    def pct(col):
        s = df[col].dropna()
        if s.empty:
            return None
        return round(float((s <= s.iloc[-1]).mean() * 100), 1)

    last = df.iloc[-1]
    return {
        "code": symbol,
        "date": str(last["date"]),
        "pe_ttm": r2(last["peTTM"]),
        "pb_mrq": r2(last["pbMRQ"]),
        "ps_ttm": r2(last["psTTM"]),
        "pe_percentile": pct("peTTM"),
        "pb_percentile": pct("pbMRQ"),
        "years": years,
    }


def get_financials(symbol, n=8):
    """最近 n 季度财务指标。返回 DataFrame[year,quarter,statDate,roeAvg,gpMargin,npMargin,netProfit,epsTTM,liabilityToAsset,CFOToNP,...]

    数据来自 baostock profit/balance/cashflow 指标接口（比率口径，非完整科目）。
    """
    bs_ensure_login()
    code = to_bs_code(symbol)
    if not code:
        return pd.DataFrame()
    rows = []
    for y, q in recent_quarters(n):
        rec = {"year": y, "quarter": q, "statDate": None,
               "roeAvg": None, "gpMargin": None, "npMargin": None,
               "netProfit": None, "epsTTM": None,
               "liabilityToAsset": None, "currentRatio": None,
               "CFOToNP": None, "CFOToOR": None}
        # 利润表
        try:
            df = _rs_to_df(bs.query_profit_data(code=code, year=y, quarter=q))
            if not df.empty:
                r = df.iloc[0]
                rec.update(statDate=r.get("statDate"),
                           roeAvg=safe_float(r.get("roeAvg")),
                           gpMargin=safe_float(r.get("gpMargin")),
                           npMargin=safe_float(r.get("npMargin")),
                           netProfit=safe_float(r.get("netProfit")),
                           epsTTM=safe_float(r.get("epsTTM")))
        except Exception:
            pass
        # 资产负债（比率）
        try:
            df = _rs_to_df(bs.query_balance_data(code=code, year=y, quarter=q))
            if not df.empty:
                r = df.iloc[0]
                rec.update(liabilityToAsset=safe_float(r.get("liabilityToAsset")),
                           currentRatio=safe_float(r.get("currentRatio")))
        except Exception:
            pass
        # 现金流质量
        try:
            df = _rs_to_df(bs.query_cash_flow_data(code=code, year=y, quarter=q))
            if not df.empty:
                r = df.iloc[0]
                rec.update(CFOToNP=safe_float(r.get("CFOToNP")),
                           CFOToOR=safe_float(r.get("CFOToOR")))
        except Exception:
            pass
        rows.append(rec)
    return pd.DataFrame(rows)


def get_dupont(symbol, n=4):
    """最近 n 季度杜邦三因子分解。返回 DataFrame[statDate,dupontROE,assetStoEquity,assetTurn,nitogr,...]"""
    bs_ensure_login()
    code = to_bs_code(symbol)
    if not code:
        return pd.DataFrame()
    rows = []
    for y, q in recent_quarters(n):
        try:
            df = _rs_to_df(bs.query_dupont_data(code=code, year=y, quarter=q))
            if not df.empty:
                r = df.iloc[0]
                rows.append({
                    "statDate": r.get("statDate"),
                    "dupontROE": safe_float(r.get("dupontROE")),
                    "equityMultiplier": safe_float(r.get("dupontAssetStoEquity")),
                    "assetTurn": safe_float(r.get("dupontAssetTurn")),
                    "netMargin": safe_float(r.get("dupontNitogr")),
                    "taxBurden": safe_float(r.get("dupontTaxBurden")),
                })
        except Exception:
            pass
    return pd.DataFrame(rows)


def get_profile(symbol):
    """个股画像：名称/行业/最新基本面快照/最新价。返回 dict"""
    bs_ensure_login()
    code = to_bs_code(symbol)
    prof = {"code": _digits(symbol), "bs_code": code}

    # 行业 + 名称
    try:
        df = _rs_to_df(bs.query_stock_industry())
        if not df.empty and code in df["code"].values:
            r = df[df["code"] == code].iloc[0]
            prof["name"] = r.get("code_name")
            prof["industry"] = r.get("industry")
            prof["industry_class"] = r.get("industryClassification")
    except Exception:
        pass

    # 最新财务
    fin = get_financials(symbol, n=1)
    if not fin.empty:
        last = fin.iloc[-1]
        prof.update(latest_statDate=last.get("statDate"),
                    roe=r2(last.get("roeAvg")),
                    gpmargin=_pct(last.get("gpMargin")),
                    npmargin=_pct(last.get("npMargin")),
                    netprofit_yi=last.get("netProfit"))   # 单季净利(元)

    # 最新价 + PE
    kl = get_kline(symbol, start_date=(today_date() - timedelta(days=10)).isoformat())
    if not kl.empty:
        last = kl.iloc[-1]
        prof.update(close=r2(last["close"]), date=str(last["date"]),
                    pe=r2(last["peTTM"]), pb=r2(last["pbMRQ"]))
    return prof


def _pct(v):
    """比率小数→百分号字符串：0.52 → '52.0%'"""
    f = safe_float(v)
    return f"{f*100:.1f}%" if f is not None else None


def get_industry_peers(symbol_or_industry, limit=15):
    """同行业公司。输入 symbol(取其行业) 或行业名。返回 DataFrame[code,code_name,industry]"""
    bs_ensure_login()
    df = _rs_to_df(bs.query_stock_industry())
    if df.empty:
        return pd.DataFrame()
    bs_code = to_bs_code(symbol_or_industry)
    if bs_code and bs_code in df["code"].values:
        ind = df[df["code"] == bs_code].iloc[0]["industry"]
    else:
        ind = str(symbol_or_industry)
    peers = df[df["industry"] == ind].head(limit)
    return peers[["code", "code_name", "industry"]].reset_index(drop=True)


# ============================================================
# 技术面 — 本地计算（4 套技术面收敛为 1 套）
# ============================================================

def get_technical(symbol, days=120):
    """技术面统一评分：MA/RSI/MACD/KDJ/布林 → 0-100 评分 + 趋势判断。返回 dict"""
    df = get_kline(symbol, start_date=(today_date() - timedelta(days=int(days * 2.5))).isoformat())
    if len(df) < 30:
        return {"code": symbol, "error": f"数据不足({len(df)}行)"}

    close = df["close"].astype(float)
    price = float(close.iloc[-1])

    # 均线
    ma5 = float(close.rolling(5).mean().iloc[-1])
    ma20 = float(close.rolling(20).mean().iloc[-1])
    ma60 = float(close.rolling(60).mean().iloc[-1]) if len(close) >= 60 else None

    # RSI(14)
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, float('nan'))
    rsi = float((100 - 100 / (1 + rs)).iloc[-1]) if not math.isnan((100 - 100 / (1 + rs)).iloc[-1]) else None

    # MACD
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    macd_hist = float((dif - dea).iloc[-1] * 2)

    # 布林带
    std20 = close.rolling(20).std()
    boll_upper = float((close.rolling(20).mean() + 2 * std20).iloc[-1])
    boll_lower = float((close.rolling(20).mean() - 2 * std20).iloc[-1])

    # 评分（基准50，多空对称加减 — 强势加分、弱势扣分）
    dif_last = float(dif.iloc[-1])
    dea_last = float(dea.iloc[-1])
    score = 50
    # 均线位置（对称）
    if ma60 is not None:
        score += 10 if price > ma60 else -10
    score += 8 if price > ma20 else -8
    score += 8 if ma5 > ma20 else -8
    # 多空排列
    if ma60 is not None and ma5 > ma20 > ma60:
        score += 10                        # 多头排列
    elif ma60 is not None and ma5 < ma20 < ma60:
        score -= 10                        # 空头排列
    # RSI
    if rsi is not None:
        if rsi > 80:
            score -= 10                    # 超买
        elif rsi < 20:
            score += 8                     # 超卖反弹
        elif 40 <= rsi <= 65:
            score += 5                     # 健康上行区
    # MACD（区分零轴上下：零轴下金叉是弱反弹）
    if macd_hist > 0:
        score += 5
    if dif_last > 0:
        score += 5                         # 零轴上方强势
    if dif_last > dea_last:
        score += 3 if dif_last < 0 else 5  # 金叉(零轴下弱/零轴上强)
    # 布林位置
    if boll_lower and boll_upper and boll_lower > 0:
        if price <= boll_lower * 1.01:
            score += 5                     # 触及下轨超卖
        elif price >= boll_upper * 0.99:
            score -= 5                     # 触及上轨超买
    score = max(0, min(100, int(round(score))))

    # 趋势
    if ma60 is not None and price > ma60 and price > ma20:
        trend = "上行"
    elif ma60 is not None and price < ma60 and price < ma20:
        trend = "下行"
    else:
        trend = "震荡"

    return {
        "code": symbol, "price": round(price, 2), "date": str(df["date"].iloc[-1]),
        "ma5": r2(ma5), "ma20": r2(ma20), "ma60": r2(ma60),
        "rsi14": r2(rsi), "macd_hist": r2(macd_hist),
        "dif": r2(float(dif.iloc[-1])), "dea": r2(float(dea.iloc[-1])),
        "boll_upper": r2(boll_upper), "boll_lower": r2(boll_lower),
        "score": int(score), "trend": trend,
    }


# ============================================================
# 取数函数 — akshare 补充（易封，全部降级兜底）
# ============================================================

def get_realtime(symbol):
    """实时行情。akshare 失败 → 降级 baostock 最近交易日收盘(T+1)"""
    s = _digits(symbol)
    try:
        df = _ak_call(ak.stock_zh_a_spot_em)
        m = df[df["代码"].astype(str) == s]
        if m.empty:
            raise AkshareUnavailable("未找到")
        r = m.iloc[0]
        return {"code": s, "name": r.get("名称"), "price": safe_float(r.get("最新价")),
                "pct": safe_float(r.get("涨跌幅")), "turnover": safe_float(r.get("换手率")),
                "amount": safe_float(r.get("成交额")), "source": "akshare"}
    except Exception:
        # 降级 baostock
        try:
            kl = get_kline(symbol, start_date=(today_date() - timedelta(days=7)).isoformat())
            if kl.empty:
                raise DataUnavailable()
            last = kl.iloc[-1]
            return {"code": s, "price": r2(last["close"]), "date": str(last["date"]),
                    "source": "baostock(T+1)", "note": "实时不可得,用最近交易日收盘"}
        except Exception:
            return {"code": s, "error": "数据不可得"}


def get_fund_flow(symbol):
    """个股资金流（近5日主力净流入）。akshare 失败 → 标注不可得"""
    s = _digits(symbol)
    try:
        mkt = "sh" if s.startswith("6") else "sz"
        df = _ak_call(ak.stock_individual_fund_flow, stock=s, market=mkt)
        {c: c for c in df.columns}
        recent = df.tail(5)
        return {"code": s, "source": "akshare",
                "rows": recent.to_dict("records"),
                "columns": list(df.columns)}
    except Exception as e:
        return {"code": s, "error": "数据不可得(akshare被封/接口变更)", "detail": str(e)}


def get_north_flow(days=5):
    """北向资金近 N 日净流入。akshare 失败 → 标注"""
    try:
        df = _ak_call(ak.stock_hsgt_hist_em, symbol="沪股通")
        return {"source": "akshare", "rows": df.tail(days).to_dict("records"),
                "columns": list(df.columns)}
    except Exception as e:
        return {"error": "数据不可得(akshare)", "detail": str(e),
                "fallback": "用 WebSearch 搜'北向资金今日净流入'"}


def get_north_flow_series(days: int = 10, symbol: str = "沪股通") -> dict:
    """北向资金按日序列：逐日净流入列表（升序，最新在后）。

    基于 get_north_flow 的原始数据做时间序列整理，便于画趋势/算均值。
    """
    raw = get_north_flow(days=days)
    if "rows" not in raw or not raw["rows"]:
        return {**raw, "series": [], "note": "原始数据不可得，无法生成序列"}

    series = []
    for row in raw["rows"]:
        date = _pick_column(row, ("日期",)) or _pick_column(row, ("date",))
        net = safe_float(_pick_column(row, ("净买",), exclude=("占比",)))
        if date is None:
            continue
        series.append({"date": str(date), "net_buy": net})

    series.sort(key=lambda x: x["date"])
    valid = [x["net_buy"] for x in series if x["net_buy"] is not None]
    return {
        "symbol": symbol,
        "days": days,
        "series": series,
        "mean_net_buy": round(sum(valid) / len(valid), 2) if valid else None,
        "note": "净买额单位与 akshare 原始列一致；None 表示当日数据缺失",
    }


def get_dragon_tiger(trade_date=None):
    """龙虎榜。akshare 失败 → 标注"""
    d = (trade_date or today_str()).replace("-", "")
    try:
        df = _ak_call(ak.stock_lhb_detail_em, start_date=d, end_date=d)
        return {"date": d, "source": "akshare", "count": len(df),
                "rows": df.head(20).to_dict("records"), "columns": list(df.columns)}
    except Exception as e:
        return {"date": d, "error": "数据不可得(akshare)", "detail": str(e)}


def _pick_column(row: dict, must_have: tuple, exclude: tuple = ()) -> object:
    """按关键词容错取列值（akshare 列名常随版本变动）"""
    for k, v in row.items():
        if all(w in k for w in must_have) and not any(w in k for w in exclude):
            return v
    return None


def _aggregate_lhb_rows(rows: list, top: int = 10) -> list:
    """龙虎榜原始行按标的聚合：上榜次数 + 净买额合计，按净买额降序。

    纯函数（不联网），单测覆盖。
    """
    agg = {}
    for row in rows:
        code = str(_pick_column(row, ('代码',)) or _pick_column(row, ('code',)) or '').strip()
        if not code:
            continue
        name = _pick_column(row, ('名称',)) or ''
        net = safe_float(_pick_column(row, ('净买额',), exclude=('占比', '成交')))
        info = agg.setdefault(code, {'code': code, 'name': str(name),
                                     'count': 0, 'net_buy_sum': 0.0})
        info['count'] += 1
        if net is not None:
            info['net_buy_sum'] += net
    ranked = sorted(agg.values(), key=lambda x: x['net_buy_sum'], reverse=True)
    return ranked[:top]


def _aggregate_lhb_multiday(days: list, top: int = 10) -> list:
    """跨日龙虎榜聚合：对多日原始行按标的合并（纯函数，单测覆盖）。

    Args:
        days: 每日原始行列表的列表（如 [day1_rows, day2_rows, ...]）
        top: 按净买额合计降序截断
    """
    merged = []
    for day_rows in days:
        merged.extend(day_rows)
    return _aggregate_lhb_rows(merged, top=top)


def get_dragon_tiger_multi_day(days: int = 3, top: int = 10) -> dict:
    """近 N 日龙虎榜跨日聚合：按标的汇总上榜次数与净买入合计。

    单日上榜多次（不同上榜原因）会合并；跨日重复上榜同样合并，
    用于识别"反复被资金关照"的标的。
    """
    all_rows = []
    day_sources = []
    for offset in range(days):
        trade_date = (today_date() - timedelta(days=offset)).isoformat().replace("-", "")
        raw = get_dragon_tiger(trade_date)
        if raw.get('rows'):
            all_rows.extend(raw['rows'])
            if raw.get('date'):   # 源降级路径可能缺 date，混入 None 会让 sorted 崩溃
                day_sources.append(raw['date'])
    if not all_rows:
        return {'days': days, 'days_with_data': [], 'summary': [],
                'note': '近 N 日均无龙虎榜数据（节假日或源不可得）'}
    return {
        'days': days,
        'days_with_data': sorted(day_sources),
        # all_rows 已是展平的行列表，按单日组形式传入聚合
        'summary': _aggregate_lhb_multiday([all_rows], top=top),
        'note': '跨日聚合：count=上榜次数（跨日累计），net_buy_sum=区间净买额合计',
    }


def get_dragon_tiger_summary(trade_date=None, top: int = 10) -> dict:
    """龙虎榜聚合摘要：按标的汇总上榜次数与净买入合计，输出 TOP 净买榜。

    单日单标的可上榜多次（不同上榜原因），summary 按 code 合并计数。
    """
    raw = get_dragon_tiger(trade_date)
    if 'rows' not in raw or not raw['rows']:
        return {**raw, 'summary': [], 'note': '原始数据不可得，无法聚合'}
    summary = _aggregate_lhb_rows(raw['rows'], top=top)
    return {
        'date': raw.get('date'),
        'source': raw.get('source'),
        'raw_count': raw.get('count', len(raw['rows'])),
        'summary': summary,
        'note': f'按标的聚合，TOP{top} 净买额降序；净买额单位与 akshare 原始列一致',
    }


def get_sector_flow(top=15):
    """板块资金流（行业）。akshare 失败 → 标注"""
    try:
        df = _ak_call(ak.stock_sector_fund_flow_rank, indicator="今日", sector_type="行业资金流")
        return {"source": "akshare", "rows": df.head(top).to_dict("records"),
                "columns": list(df.columns)}
    except Exception as e:
        return {"error": "数据不可得(akshare)", "detail": str(e),
                "fallback": "用 WebSearch 搜'今日行业资金流向'"}


# ============================================================
# 同花顺资金流（概念/行业）— 2026-08-16 新增 · 资金共振可靠源
# 东财 push2 资金流域名常被网络拒连 → 资金强度优先用同花顺(净额单位=亿) + 龙虎榜(dragon)
# ============================================================

def get_concept_flow(indicator="即时"):
    """同花顺概念资金流（净额单位=亿）。indicator: 即时/3日排行/5日排行/10日排行/20日排行。
    列含 行业(概念名)/净额/领涨股/领涨股-涨跌幅/公司家数 → 板块资金强度+资金龙头定位。"""
    try:
        df = _ak_call(ak.stock_fund_flow_concept, symbol=indicator)
        return {"source": "ths", "indicator": indicator,
                "rows": df.to_dict("records"), "columns": list(df.columns)}
    except Exception as e:
        return {"source": "ths", "indicator": indicator,
                "error": "数据不可得(akshare/同花顺)", "detail": str(e)}


def get_industry_flow(indicator="即时"):
    """同花顺行业资金流（净额单位=亿）。indicator: 即时/3日排行/5日排行/10日排行/20日排行。
    列含 行业/净额/流入资金/流出资金/领涨股 → 行业资金强度。"""
    try:
        df = _ak_call(ak.stock_fund_flow_industry, symbol=indicator)
        return {"source": "ths", "indicator": indicator,
                "rows": df.to_dict("records"), "columns": list(df.columns)}
    except Exception as e:
        return {"source": "ths", "indicator": indicator,
                "error": "数据不可得(akshare/同花顺)", "detail": str(e)}


# ============================================================
# 涨停板行情池（东财 akshare）— 2026-08-15 新增 · 供 limitup skill 使用
# ============================================================

def _norm_date(s):
    """校验并归一日期为 YYYYMMDD；非日期(股票代码等)返回 None(自动找最近交易日)"""
    if s is None:
        return None
    t = re.sub(r"[^0-9]", "", str(s))
    if len(t) == 8 and 20000000 <= int(t) <= 21000000:
        return t
    return None


_TRADE_CACHE = {}


def _is_trade_day(ymd):
    """ymd(YYYYMMDD) 是否交易日。baostock 交易日历，带缓存。日历不可得时放行(不阻塞)。"""
    if ymd in _TRADE_CACHE:
        return _TRADE_CACHE[ymd]
    bs_ensure_login()
    d = datetime.strptime(ymd, "%Y%m%d")
    s = (d - timedelta(days=1)).strftime("%Y-%m-%d")
    e = (d + timedelta(days=1)).strftime("%Y-%m-%d")
    ok = True
    try:
        rs = bs.query_trade_dates(start_date=s, end_date=e)
        while rs.error_code == "0" and rs.next():
            row = rs.get_row_data()
            if len(row) >= 2 and row[0] == d.strftime("%Y-%m-%d"):
                ok = (row[1] == "1")
    except Exception:
        ok = True
    _TRADE_CACHE[ymd] = ok
    return ok


def _latest_trade_date():
    """最近一个已完成的交易日(YYYYMMDD)。baostock 交易日历，非交易日(周末/节假日)回落。
    当日交易未收盘(<15:00)回落上一交易日——避免盘前/盘中把「今日」当数据日(akshare 会静默回退到昨日数据却标成今日)。失败 → today。"""
    bs_ensure_login()
    now = datetime.now()
    today = now
    start = (today - timedelta(days=15)).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")
    last = None
    try:
        rs = bs.query_trade_dates(start_date=start, end_date=end)
        while rs.error_code == "0" and rs.next():
            row = rs.get_row_data()
            if len(row) >= 2 and row[1] == "1":
                last = row[0]
    except Exception:
        pass
    if last:
        ld = last.replace("-", "")
        if ld == today.strftime("%Y%m%d") and now.time() < time(15, 0):
            # 今日交易未结束：回退到上一交易日(倒查,排除非交易日)
            d = datetime.strptime(ld, "%Y%m%d")
            for _ in range(10):
                d -= timedelta(days=1)
                ymd = d.strftime("%Y%m%d")
                if _is_trade_day(ymd):
                    return ymd
            return ld  # 兜底
        return ld
    return today.strftime("%Y%m%d")


def _zt_pool(ak_fn, date=None, max_lookback=5):
    """通用：拉东财涨停板行情池，自动回退到最近有数据的交易日。
    ak_fn: ak.stock_zt_pool_em 等。返回 {date, source, rows, columns}，失败标 '数据不可得' 不抛异常。
    date 无效/非交易日时，用 baostock 交易日历落到真正的最近交易日，避免 akshare 对非交易日标错日期。"""
    base = None
    if _norm_date(date):
        try:
            base = datetime.strptime(_norm_date(date), "%Y%m%d")
        except Exception:
            base = None
    if base is None:
        base = datetime.strptime(_latest_trade_date(), "%Y%m%d")
    for i in range(max_lookback):
        try_d = (base - timedelta(days=i)).strftime("%Y%m%d")
        if not _is_trade_day(try_d):
            continue
        try:
            df = _ak_call(ak_fn, date=try_d)
            if df is not None and not df.empty:
                return {"date": try_d, "source": "akshare",
                        "rows": df.to_dict("records"), "columns": list(df.columns)}
        except Exception:
            continue
    return {"date": None, "source": "akshare",
            "error": f"数据不可得(近{max_lookback}个交易日无{ak_fn.__name__}数据)", "rows": [], "columns": []}


def get_limitup_pool(date=None):
    """今日涨停池：封板资金/首次封板时间/炸板次数/连板数/换手率/流通市值/所属行业（涨停质量核心）"""
    return _zt_pool(ak.stock_zt_pool_em, date)


def get_limitup_previous(date=None):
    """昨日涨停池(今日表现)：涨跌幅/涨速/昨日连板数 → 晋级率/溢价"""
    return _zt_pool(ak.stock_zt_pool_previous_em, date)


def get_limitup_zbgc(date=None):
    """炸板股池：首封时间/炸板次数 → 分歧度/情绪"""
    return _zt_pool(ak.stock_zt_pool_zbgc_em, date)


def get_limitup_strong(date=None):
    """强势股池：是否新高/量比/入选理由 → 强势追踪"""
    return _zt_pool(ak.stock_zt_pool_strong_em, date)


def get_limitup_subnew(date=None):
    """次新股池：开板几日/上市日期 → 次新弹性"""
    return _zt_pool(ak.stock_zt_pool_sub_new_em, date)


def get_news(symbol):
    """个股新闻。akshare 失败 → 提示用 WebSearch"""
    s = _digits(symbol)
    try:
        df = _ak_call(ak.stock_news_em, symbol=s)
        return {"code": s, "source": "akshare", "count": len(df),
                "rows": df.head(10).to_dict("records"), "columns": list(df.columns)}
    except Exception as e:
        return {"code": s, "error": "数据不可得(akshare)", "detail": str(e),
                "fallback": f"用 WebSearch 搜'{symbol} 最新消息'"}


def get_macro_overseas():
    """海外宏观数据清单（实际值由 skill 层 WebSearch 获取，本函数只给采集清单）"""
    return {
        "note": "海外宏观数据由 skill 层 WebSearch 获取（akshare/baostock 均无）",
        "checklist": [
            {"item": "美债10Y收益率", "safe": "<4.0%", "danger": ">4.5%", "source": "TradingView/新浪"},
            {"item": "美元指数 DXY", "safe": "<96", "danger": ">100", "source": "TradingView"},
            {"item": "CME加息概率", "safe": "<30%", "danger": ">50%", "source": "cmegroup.com"},
            {"item": "VIX恐慌指数", "safe": "<20", "danger": ">25", "source": "TradingView"},
            {"item": "WTI原油", "safe": "—", "danger": "急涨=地缘升温", "source": "新浪/东方财富"},
        ],
    }


# ============================================================
# 取数函数 — 研报/一致预期（akshare，radar + eval Step5 前瞻数）
# ============================================================

def get_profit_forecast(symbol):
    """机构一致预期：前瞻净利/EPS + 覆盖机构数 + 分歧度。

    主源 同花顺一致预期(per-stock, 干净)；备源 东财盈利预测总表(仅EPS)。
    修 eval Step5 前瞻 PEG 的净利输入(原来只能 WebSearch 🔴)。
    返回: {code, source, years:[{year,net_profit_yi(均值),eps,n_institutions,np_min,np_max,divergence}],
           fwd_cagr_pct, note} 或降级 {code, error, fallback}
    """
    s = _digits(symbol)
    # --- 主源：同花顺一致预期（净利润 + EPS，按年度合并）---
    try:
        np_df = _ak_call(ak.stock_profit_forecast_ths, symbol=s, indicator="预测年报净利润")
        eps_df = _ak_call(ak.stock_profit_forecast_ths, symbol=s, indicator="预测年报每股收益")
        eps_by_year = {}
        if eps_df is not None and not eps_df.empty:
            for _, r in eps_df.iterrows():
                eps_by_year[str(r.get("年度"))] = safe_float(r.get("均值"))
        years = []
        for _, r in np_df.iterrows():
            yr = str(r.get("年度"))
            npm = safe_float(r.get("均值"))          # 净利润均值(亿)
            lo, hi = safe_float(r.get("最小值")), safe_float(r.get("最大值"))
            spread = round((hi - lo) / npm * 100, 1) if (npm and npm != 0) else None
            div = ("高" if (spread or 0) > 100 else "中" if (spread or 0) > 50 else "低") if spread is not None else "—"
            years.append({
                "year": yr, "net_profit_yi": npm, "eps": eps_by_year.get(yr),
                "n_institutions": int(safe_float(r.get("预测机构数")) or 0),
                "np_min": lo, "np_max": hi, "np_spread_pct": spread, "divergence": div,
            })
        years = [y for y in years if y["year"] and y["year"] != "None"]
        cagr = None
        valid = [y for y in years if y["net_profit_yi"]]
        if len(valid) >= 2 and valid[0]["net_profit_yi"] and valid[0]["net_profit_yi"] > 0:
            n = len(valid) - 1
            ratio = valid[-1]["net_profit_yi"] / valid[0]["net_profit_yi"]
            cagr = round((ratio ** (1 / n) - 1) * 100, 1) if ratio > 0 else None
        if years:
            return {"code": s, "source": "akshare:同花顺一致预期", "years": years,
                    "fwd_cagr_pct": cagr,
                    "note": "净利润=均值(亿)；n_institutions=覆盖机构数；divergence=预测分歧(高=不确定)"}
    except Exception as e:
        _ths_err = str(e)
    else:
        _ths_err = "空表"
    # --- 备源：东财盈利预测总表（无 symbol 参数，本地按代码筛，仅 EPS）---
    try:
        big = _ak_call(ak.stock_profit_forecast_em)
        m = big[big["代码"].astype(str) == s]
        if not m.empty:
            row = m.iloc[0]
            eps_cols = [c for c in big.columns if re.match(r"^\d{4}预测每股收益$", str(c))]
            years = [{"year": re.match(r"^(\d{4})", c).group(1), "eps": safe_float(row.get(c)),
                      "net_profit_yi": None, "n_institutions": None} for c in sorted(eps_cols)]
            return {"code": s, "source": "akshare:东财盈利预测(备源,仅EPS)",
                    "name": row.get("名称"), "years": years,
                    "n_reports": int(safe_float(row.get("研报数")) or 0),
                    "note": "同花顺一致预期不可得,降级东财总表(无净利,仅EPS)"}
    except Exception:
        pass
    return {"code": s, "error": "数据不可得(akshare研报接口)", "detail": _ths_err,
            "fallback": f"用 WebSearch 搜'{symbol} 机构 盈利预测 一致预期 净利润 2026 2027'"}


def get_research_reports(symbol, days=90):
    """研报覆盖度 + 评级 + 目标价 + 一致预期方向（radar 拥挤度/起爆前过滤）。

    研报越多=越可能已定价(拥挤)；越少+逻辑硬=起爆前候选。
    返回: {code, count_total, count_30d, count_90d, crowding, rating_dist,
           target_price_median, revision_dir, latest:[{org,rating,title,date,pdf}]} 或降级
    """
    s = _digits(symbol)
    try:
        df = _ak_call(ak.stock_research_report_em, symbol=s)
    except Exception as e:
        return {"code": s, "error": "数据不可得(akshare研报列表)", "detail": str(e),
                "fallback": f"用 WebSearch 搜'{symbol} 券商研报 首次覆盖 评级'"}
    if df is None or df.empty:
        return {"code": s, "count_total": 0, "crowding": "无覆盖",
                "note": "无券商研报覆盖(可能=太冷门或太早期)", "source": "akshare:东财研报"}

    name = str(df.iloc[0].get("股票简称", ""))
    cut30 = (today_date() - timedelta(days=30)).isoformat()
    cut90 = (today_date() - timedelta(days=days)).isoformat()
    dates = df["日期"].astype(str)
    count_30d = int((dates >= cut30).sum())
    count_90d = int((dates >= cut90).sum())
    crowding = ("拥挤(近3月≥15篇,大概率已定价)" if count_90d >= 15
                else "温和(近3月5-14篇)" if count_90d >= 5
                else "冷门(近3月<5篇,若逻辑硬=起爆前)")

    rating_dist = {}
    try:
        rating_dist = {str(k): int(v) for k, v in df["东财评级"].value_counts().items()}
    except Exception:
        pass

    # 一致预期方向：近前瞻年 EPS 按报告日期趋势（新报告 vs 旧报告）
    revision_dir = "数据不足"
    try:
        this_yr = today_date().year
        fwd_cols = [c for c in df.columns if re.match(r"^\d{4}-盈利预测-收益$", str(c))]
        near = None
        for c in sorted(fwd_cols):
            y = int(re.match(r"^(\d{4})", c).group(1))
            if y >= this_yr:
                near = c
                break
        if near:
            pairs = []
            for _, r in df.iterrows():
                e = safe_float(r.get(near))
                d = str(r.get("日期"))
                if e is not None and len(d) >= 10:
                    pairs.append((d, e))
            pairs.sort()
            if len(pairs) >= 4:
                h = len(pairs) // 2
                old = sum(x[1] for x in pairs[:h]) / h
                new = sum(x[1] for x in pairs[h:]) / (len(pairs) - h)
                revision_dir = ("上调" if new > old * 1.02 else "下调" if new < old * 0.98 else "持平")
    except Exception:
        pass

    # 目标价中枢（近 days 天机构评级明细）
    tp_median, tp_n = None, 0
    try:
        rec = _ak_call(ak.stock_institute_recommend_detail, symbol=s)
        rec = rec[rec["股票代码"].astype(str) == s]      # 防 akshare 忽略 symbol 返回全市场表(污染中枢)
        rec = rec[rec["评级日期"].astype(str) >= cut90]
        tps = [safe_float(x) for x in rec["目标价"] if safe_float(x)]
        if tps:
            tps.sort()
            tp_median, tp_n = round(tps[len(tps) // 2], 2), len(tps)
    except Exception:
        pass

    latest = []
    for _, r in df.sort_values("日期", ascending=False).head(8).iterrows():
        latest.append({"org": r.get("机构"), "rating": r.get("东财评级"),
                       "title": r.get("报告名称"), "date": str(r.get("日期")),
                       "pdf": r.get("报告PDF链接")})
    return {"code": s, "name": name, "source": "akshare:东财研报+机构评级",
            "count_total": len(df), "count_30d": count_30d, "count_90d": count_90d,
            "crowding": crowding, "rating_dist": rating_dist,
            "target_price_median": tp_median, "target_n": tp_n,
            "revision_dir": revision_dir, "latest": latest}


# ============================================================
# 命令行入口
# ============================================================

def _print(obj):
    if isinstance(obj, pd.DataFrame):
        print(obj.to_string())
    else:
        print(json.dumps(obj, ensure_ascii=False, default=str, indent=2))


_DISPATCH = {
    "kline": lambda a: get_kline(a).tail(10),
    "klinepath": get_kline_path,
    "valuation": get_valuation,
    "financials": lambda a: get_financials(a, n=8),
    "dupont": lambda a: get_dupont(a, n=4),
    "profile": get_profile,
    "peers": get_industry_peers,
    "technical": get_technical,
    "realtime": get_realtime,
    "fundflow": get_fund_flow,
    "north": lambda a: get_north_flow(),
    "dragon": lambda a: get_dragon_tiger(),
    "sector": lambda a: get_sector_flow(),
    "news": get_news,
    "macro": lambda a: get_macro_overseas(),
    "profitcast": get_profit_forecast,
    "reports": get_research_reports,
    "ztpool": lambda a: get_limitup_pool(a),
    "ztprev": lambda a: get_limitup_previous(a),
    "ztzbgc": lambda a: get_limitup_zbgc(a),
    "ztstrong": lambda a: get_limitup_strong(a),
    "ztsubnew": lambda a: get_limitup_subnew(a),
    "conceptflow": lambda a: get_concept_flow(a if a in ("即时", "3日排行", "5日排行", "10日排行", "20日排行") else "即时"),
    "industryflow": lambda a: get_industry_flow(a if a in ("即时", "3日排行", "5日排行", "10日排行", "20日排行") else "即时"),
}

# 不吃股票代码的命令（market 级/全局级）——代码校验跳过它们
_NO_SYMBOL_CMDS = {"north", "dragon", "sector", "macro"}

# 参数是概念/行业名或自带默认的命令——不是股票代码，不按代码格式校验
_TAKES_NAME_CMDS = {"conceptflow", "industryflow", "ztpool", "ztprev",
                    "ztzbgc", "ztstrong", "ztsubnew"}

# 剩下的都是「给股票代码」的命令：CLI 入口统一做格式校验
_NEEDS_SYMBOL = set(_DISPATCH) - _NO_SYMBOL_CMDS - _TAKES_NAME_CMDS


def _selftest(code):
    print(f"\n{'#'*60}\n# data_fetch.py 自测 — {code}\n{'#'*60}")
    # reliable commands first; profile/realtime skipped (hang-prone on win32: query_stock_industry all-stocks + akshare realtime)
    test_order = ["valuation", "financials", "dupont", "technical", "klinepath", "profitcast", "reports", "fundflow"]
    skip = {"profile", "realtime"}  # known hang-prone
    for name in test_order:
        if name in skip:
            print(f"\n{'='*25} {name} SKIP (known hang-prone) {'='*25}")
            continue
        if name not in _DISPATCH:
            print(f"\n{'='*25} {name} SKIP (not in dispatch) {'='*25}")
            continue
        print(f"\n{'='*25} {name} {'='*25}")
        try:
            fn = _DISPATCH[name]
            _print(fn(code))
        except Exception as e:
            print(f"FAIL: {type(e).__name__}: {e}")


# 命令描述表：--help 一级帮助用（lambda 包装无 docstring，裸名帮助对 agent 自发现无意义）。
# 新增命令必须在此登记描述（守口测试会咬裸名帮助）。
COMMAND_DOCS = {
    "kline": "日 K 线（区间+复权可选），返回近 10 行",
    "klinepath": "近 days 日 K 线路径（读走势用）：日期/收盘/涨跌%/换手 + 涨停跌停标记 + 区间统计",
    "valuation": "PE/PB/PS 当前值 + 历史分位（默认近 5 年）",
    "financials": "近 n 期财务摘要（营收/净利/ROE 等）",
    "dupont": "近 n 期杜邦分解（ROE 拆解为利润率/周转/杠杆）",
    "profile": "个股画像：名称/行业/最新基本面快照/最新价",
    "peers": "同行业公司列表（输入 symbol 取其行业，或直接给行业名）",
    "technical": "技术面统一评分：MA/RSI/MACD/KDJ/布林 → 0-100 评分 + 趋势判断",
    "realtime": "实时行情（akshare 失败 → 降级 baostock 最近交易日收盘，T+1）",
    "fundflow": "个股资金流（近 5 日主力净流入）",
    "north": "北向资金：近 N 日净流入汇总或逐日序列（--series）",
    "dragon": "龙虎榜：单日原始榜单 / --summary 按标的聚合 / --days 跨日聚合",
    "sector": "板块资金流排行（行业）",
    "news": "个股新闻（akshare 失败 → 提示用 WebSearch）",
    "macro": "宏观海外数据速览",
    "profitcast": "机构一致预期：前瞻净利/EPS + 覆盖机构数 + 分歧度",
    "reports": "研报覆盖度 + 评级 + 目标价 + 一致预期方向（radar 拥挤度/起爆前过滤）",
    "ztpool": "今日涨停池（现价/封单/连板数）",
    "ztprev": "昨日涨停今日表现（晋级率/溢价）",
    "ztzbgc": "炸板股回顾（曾涨停未封住）",
    "ztstrong": "强势股池（连续强势）",
    "ztsubnew": "次新股池",
    "conceptflow": "概念板块资金流（即时/3日/5日/10日/20日排行）",
    "industryflow": "行业板块资金流（同上周期可选）",
}


def build_arg_parser() -> argparse.ArgumentParser:
    """构建 CLI 参数解析器（argparse 化：子命令帮助/参数说明/--version）"""
    parser = argparse.ArgumentParser(
        prog="data_fetch",
        description="统一投研数据层——多源实时取数（baostock 主源 + akshare 补充），"
                    "标准 schema、三级降级、绝不抛异常中断",
        epilog="数据不可得时返回空结果并标注，属预期行为。全部命令实测状态见 data_sources.md\n"
               "命令详情：data_fetch <命令> --help",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version="data_fetch 0.4.0")
    sub = parser.add_subparsers(dest="command", metavar="命令")

    def _add(name, help_text, arg_help="股票代码（baostock 格式或 6 位，如 600519 / sh.600519）"):
        # docstring 可能含 %（占比字样），argparse help 走 % 格式化需转义
        p = sub.add_parser(name, help=help_text.replace("%", "%%"))
        if name not in _NO_SYMBOL_CMDS:
            # market 级命令（north/dragon/sector/macro）不吃代码——
            # 之前统一挂 positional symbol，`north 600519` 会被莫名接受（误导）
            p.add_argument("symbol", nargs="?", default="600519", help=arg_help)
        return p

    for _cmd_name, _func in _DISPATCH.items():
        _doc = (COMMAND_DOCS.get(_cmd_name)
                or (_func.__doc__ or "").strip().splitlines()[0]
                or _cmd_name)
        _add(_cmd_name, _doc)

    # 参数透传增强：为有可选参数的 impl 暴露 CLI 选项（impl 签名早已支持，
    # 此前 dispatch 只透传 symbol，历史行情/龙虎榜日期/北向序列形同虚设）
    sub.choices["kline"].add_argument(
        "--start", default=None, help="开始日期 YYYY-MM-DD（默认近 40 交易日）")
    sub.choices["kline"].add_argument(
        "--end", default=None, help="结束日期 YYYY-MM-DD（默认今天）")
    sub.choices["kline"].add_argument(
        "--adjust", choices=["1", "2", "3"], default="2",
        help="复权：1 后复权 / 2 前复权（默认）/ 3 不复权")
    sub.choices["dragon"].add_argument(
        "--date", default=None, help=" trade_date YYYY-MM-DD（默认今天；历史榜单回看）")
    sub.choices["dragon"].add_argument(
        "--days", type=int, default=0,
        help="跨日聚合窗口：近 N 日上榜次数/净买合计（默认 0=仅当日原始榜单；与 --date 互斥，--days 优先）")
    sub.choices["dragon"].add_argument(
        "--top", type=int, default=10, help="聚合输出 TOP N（默认 10，配合 --days/--summary）")
    sub.choices["dragon"].add_argument(
        "--summary", action="store_true",
        help="当日榜单按标的聚合（上榜次数/净买合计 TOP；--days 优先于本项）")
    sub.choices["north"].add_argument(
        "--days", type=int, default=5, help="回看天数（默认 5）")
    sub.choices["north"].add_argument(
        "--channel", default="沪股通", help="北向通道：沪股通（默认）/ 深股通（--series 时用）")
    sub.choices["north"].add_argument(
        "--series", action="store_true", help="输出逐日序列（默认输出近 N 日净流入汇总）")
    sub.choices["technical"].add_argument(
        "--days", type=int, default=120, help="技术面回看交易日数（默认 120）")

    _p_selftest = sub.add_parser("selftest", help="一键自测（除 profile/realtime 外全部命令）")
    _p_selftest.add_argument("symbol", nargs="?", default="600519",
                             help="自测用股票代码（默认 600519）")
    return parser


def main(argv=None):
    """CLI 入口。argv 可注入（测试用），默认取 sys.argv[1:]"""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return
    cmd = args.command
    arg = getattr(args, "symbol", None)   # market 级子命令已无 positional symbol
    try:
        try:
            if cmd == "selftest":
                _selftest(arg)
            elif cmd == "kline":
                if arg and cmd in _NEEDS_SYMBOL and to_bs_code(arg) is None:
                    raise InvalidSymbol(f"无法识别的股票代码: {arg}")
                _print(get_kline(arg, args.start, args.end, args.adjust).tail(10))
            elif cmd == "dragon":
                date = getattr(args, "date", None)
                days = getattr(args, "days", 0) or 0
                top = getattr(args, "top", 10)
                if days > 0:
                    _print(get_dragon_tiger_multi_day(days=days, top=top))
                elif getattr(args, "summary", False):
                    _print(get_dragon_tiger_summary(trade_date=date, top=top))
                else:
                    _print(get_dragon_tiger(date))
            elif cmd == "north":
                if args.series:
                    _print(get_north_flow_series(days=args.days, symbol=args.channel))
                else:
                    _print(get_north_flow(days=args.days))
            elif cmd == "technical":
                if arg and cmd in _NEEDS_SYMBOL and to_bs_code(arg) is None:
                    raise InvalidSymbol(f"无法识别的股票代码: {arg}")
                _print(get_technical(arg, days=args.days))
            elif cmd in _DISPATCH:
                # 入口统一校验：吃代码的命令参数存在但无法识别时前置拦截
                if arg and cmd in _NEEDS_SYMBOL and to_bs_code(arg) is None:
                    raise InvalidSymbol(f"无法识别的股票代码: {arg}")
                _print(_DISPATCH[cmd](arg))
            else:
                _print(error_payload('unknown_command', f"未知命令: {cmd}",
                                     hint=f"可用: {list(_DISPATCH.keys())} / selftest"))
                sys.exit(2)
        except (DataUnavailable, InvalidSymbol, ValueError) as e:
            _print(format_error(e))
            sys.exit(1)
        except Exception as e:
            _print(format_error(e))
            sys.exit(1)
    finally:
        bs_logout()


if __name__ == "__main__":
    main()
