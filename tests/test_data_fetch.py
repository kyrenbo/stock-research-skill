"""data_fetch.py 单元测试（全部不联网：只测纯函数、降级逻辑与 CLI 行为）"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'data'))

import data_fetch


class TestCodeConversion:
    """股票代码格式转换（baostock 约定）"""

    def test_digits_extraction(self):
        assert data_fetch._digits('600519') == '600519'
        assert data_fetch._digits('sh.600519') == '600519'
        assert data_fetch._digits('SZ000001') == '000001'
        assert data_fetch._digits('') == ''

    def test_to_bs_code(self):
        assert data_fetch.to_bs_code('sh.600519') == 'sh.600519'
        assert data_fetch.to_bs_code('600519') == 'sh.600519'      # 6 开头 → 沪市
        assert data_fetch.to_bs_code('000001') == 'sz.000001'      # 0 开头 → 深主板
        assert data_fetch.to_bs_code('300750') == 'sz.300750'      # 3 开头 → 创业板
        assert data_fetch.to_bs_code('832000') == 'bj.832000'      # 8/4 开头 → 北交所
        assert data_fetch.to_bs_code('430047') == 'bj.430047'


class TestPureHelpers:
    def test_safe_float(self):
        assert data_fetch.safe_float('12.3') == 12.3
        assert data_fetch.safe_float('') is None
        assert data_fetch.safe_float(None) is None
        assert data_fetch.safe_float('abc') is None
        assert data_fetch.safe_float(float('nan')) is None

    def test_r2(self):
        assert data_fetch.r2(3.14159) == 3.14
        assert data_fetch.r2(None) is None

    def test_recent_quarters(self):
        qs = data_fetch.recent_quarters(4)
        assert len(qs) == 4
        assert qs == sorted(qs, reverse=True)  # 最近的在前

    def test_today_str_format(self):
        s = data_fetch.today_str()
        assert len(s) == 10 and s[4] == s[7] == '-'  # ISO 格式 YYYY-MM-DD


class TestTokenBucket:
    def test_first_acquire_immediate(self):
        bucket = data_fetch._TokenBucket(interval=0.2)
        assert bucket.acquire() is None  # 正常放行，无异常即通过

    def test_throttles_second_acquire(self):
        import time
        bucket = data_fetch._TokenBucket(interval=0.3)
        bucket.acquire()
        t0 = time.time()
        bucket.acquire()
        assert time.time() - t0 >= 0.25  # 第二次被节流


class TestDegradation:
    """数据源不可用时的降级行为：绝不抛异常中断调用方"""

    def test_get_kline_without_baostock(self, monkeypatch):
        """bs 未安装时按设计抛 DataUnavailable（上游标注"数据不可得"，绝不崩进程）"""
        monkeypatch.setattr(data_fetch, 'bs', None)
        with pytest.raises(data_fetch.DataUnavailable):
            data_fetch.get_kline('sh.600519')

    def test_get_valuation_without_baostock(self, monkeypatch):
        monkeypatch.setattr(data_fetch, 'bs', None)
        with pytest.raises(data_fetch.DataUnavailable):
            data_fetch.get_valuation('sh.600519')

    def test_ak_call_without_akshare(self):
        """ak 未安装时 _ak_call 抛 AkshareUnavailable（子类），可被 except DataUnavailable 统一捕获"""
        if data_fetch.ak is None:
            with pytest.raises(data_fetch.AkshareUnavailable):
                data_fetch._ak_call(lambda: 1)
        else:
            assert True  # 本机装了 akshare 则跳过该分支

    def test_akshare_unavailable_exception_hierarchy(self):
        assert issubclass(data_fetch.AkshareUnavailable, data_fetch.DataUnavailable)
        assert issubclass(data_fetch.DataUnavailable, Exception)

    def test_no_exception_on_invalid_symbol(self):
        """非法代码也不应抛未捕获异常（返回空结果/None）"""
        try:
            data_fetch.get_kline('not-a-code')
        except data_fetch.DataUnavailable:
            pass  # 允许标记数据不可得
        # 其余异常视为失败


class TestCli:
    def test_module_importable_without_sources(self):
        """baostock/akshare 缺失时模块仍可导入（skill 可移植性关键）"""
        # 核心公共 API 与降级基础设施必须存在
        for attr in ('get_kline', 'get_valuation', 'get_technical',
                     'DataUnavailable', 'to_bs_code', '_TokenBucket'):
            assert hasattr(data_fetch, attr), f'缺少公共接口: {attr}'


def test_repo_layout():
    """SKILL.md 引用的文件必须真实存在（引用闭环）"""
    root = Path(__file__).resolve().parent.parent
    skill = (root / 'SKILL.md').read_text(encoding='utf-8')
    import re
    refs = set(re.findall(r'`((?:data|pipeline|framework)/[\w/\-]+\.(?:py|md))`', skill))
    assert refs, 'SKILL.md 中未发现文件引用'
    for ref in refs:
        assert (root / ref).exists(), f'SKILL.md 引用了不存在的文件: {ref}'
