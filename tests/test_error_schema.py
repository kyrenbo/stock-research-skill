"""统一错误 schema 测试：类型映射/负载契约/CLI 退出码/前置校验"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'data'))

import data_fetch
from data_fetch import AkshareUnavailable, DataUnavailable, InvalidSymbol, error_payload, format_error, main


class TestErrorPayload:
    def test_payload_shape(self):
        p = error_payload('data_unavailable', '没有数据')
        assert set(p['error'].keys()) == {'code', 'message', 'hint'}

    def test_default_hint_from_registry(self):
        p = error_payload('invalid_symbol', '坏代码')
        assert '600519' in p['error']['hint']   # 注册表内置示例提示

    def test_explicit_hint_overrides(self):
        p = error_payload('internal', 'x', hint='自定义提示')
        assert p['error']['hint'] == '自定义提示'


class TestFormatErrorMapping:
    def test_akshare_unavailable(self):
        assert format_error(AkshareUnavailable('被封'))['error']['code'] == 'akshare_unavailable'

    def test_baostock_keyword(self):
        p = format_error(DataUnavailable('baostock 未安装'))
        assert p['error']['code'] == 'baostock_unavailable'
        assert 'pip install baostock' in p['error']['hint']

    def test_plain_data_unavailable(self):
        assert format_error(DataUnavailable('接口变更'))['error']['code'] == 'data_unavailable'

    def test_invalid_symbol(self):
        assert format_error(InvalidSymbol('xx99'))['error']['code'] == 'invalid_symbol'

    def test_value_error_maps_to_symbol(self):
        assert format_error(ValueError('参数坏'))['error']['code'] == 'invalid_symbol'

    def test_unknown_exception_internal(self):
        p = format_error(RuntimeError('boom'))
        assert p['error']['code'] == 'internal'
        assert 'RuntimeError' in p['error']['message']


class TestNeedsSymbolPartition:
    def test_market_level_excluded(self):
        for cmd in ('north', 'dragon', 'sector', 'macro'):
            assert cmd not in data_fetch._NEEDS_SYMBOL

    def test_name_level_excluded(self):
        for cmd in ('conceptflow', 'industryflow', 'ztpool'):
            assert cmd not in data_fetch._NEEDS_SYMBOL

    def test_symbol_commands_included(self):
        for cmd in ('kline', 'valuation', 'technical', 'profitcast'):
            assert cmd in data_fetch._NEEDS_SYMBOL


class TestCliErrorExits:
    @staticmethod
    def _first_json(text):
        """stdout 契约：负载是第一个 JSON 文档（baostock 登出等库级噪音
        可能跟在后面——raw_decode 只取文档本身，不算违约）"""
        return json.JSONDecoder().raw_decode(text.lstrip())[0]

    def test_bad_symbol_payload_and_rc(self, capsys):
        """坏代码前置拦截：无网络请求即返回统一负载 + rc=1"""
        with pytest.raises(SystemExit) as e:
            main(['valuation', 'abc'])
        assert e.value.code == 1
        payload = self._first_json(capsys.readouterr().out)
        assert payload['error']['code'] == 'invalid_symbol'
        assert payload['error']['hint']   # 必须带可操作提示

    def test_symbol_with_exchange_prefix_ok(self, capsys, monkeypatch):
        """sh600519 合法格式通过校验后进入 dispatch（这里 mock 掉数据层避免网络）"""
        monkeypatch.setitem(data_fetch._DISPATCH, 'valuation',
                            lambda a: {'ok': True, 'symbol': a})
        main(['valuation', 'sh600519'])
        payload = self._first_json(capsys.readouterr().out)
        assert payload == {'ok': True, 'symbol': 'sh600519'}

    def test_unexpected_exception_internal_payload(self, capsys, monkeypatch):
        """意外异常兜底：internal 负载 + rc=1，不 dump 裸 traceback

        kline 走参数透传分支（不走 _DISPATCH），mock 点在 get_kline 本身；
        兜底逻辑对透传分支同样生效。"""
        def boom(*a, **kw):
            raise RuntimeError('意外炸点')
        monkeypatch.setattr(data_fetch, 'get_kline', boom)
        with pytest.raises(SystemExit) as e:
            main(['kline', '600519'])
        assert e.value.code == 1
        assert self._first_json(capsys.readouterr().out)['error']['code'] == 'internal'


class TestParamPassthrough:
    """参数透传增强：impl 的可选参数在 CLI 真实可达（此前 dispatch 只透传 symbol）"""

    def test_kline_dates_and_adjust_reach_impl(self, capsys, monkeypatch):
        import pandas as pd
        captured = {}

        def fake_kline(symbol, start_date=None, end_date=None, adjustflag="2"):
            captured.update(symbol=symbol, start=start_date,
                            end=end_date, adjust=adjustflag)
            return pd.DataFrame({'close': [1, 2]})   # get_kline 契约：DataFrame
        monkeypatch.setattr(data_fetch, 'get_kline', fake_kline)
        rc = main(['kline', '600519', '--start', '2026-01-01',
                   '--end', '2026-06-30', '--adjust', '3'])
        assert rc in (0, None)   # 成功路径自然返回（失败才 sys.exit 非零）
        assert captured == {'symbol': '600519', 'start': '2026-01-01',
                            'end': '2026-06-30', 'adjust': '3'}

    def test_kline_defaults(self, capsys, monkeypatch):
        import pandas as pd
        captured = {}

        def fake_kline(symbol, start_date=None, end_date=None, adjustflag="2"):
            captured.update(start=start_date, adjust=adjustflag)
            return pd.DataFrame({'close': [1]})
        monkeypatch.setattr(data_fetch, 'get_kline', fake_kline)
        main(['kline', '600519'])
        assert captured == {'start': None, 'adjust': '2'}   # 默认前复权

    def test_dragon_date_reaches_impl(self, capsys, monkeypatch):
        captured = {}
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: captured.update(d=trade_date) or {'ok': 1})
        main(['dragon', '--date', '2026-06-01'])
        assert captured == {'d': '2026-06-01'}

    def test_north_series_switch(self, capsys, monkeypatch):
        calls = []
        monkeypatch.setattr(data_fetch, 'get_north_flow_series',
                            lambda days, symbol: calls.append(('series', days, symbol)) or {})
        monkeypatch.setattr(data_fetch, 'get_north_flow',
                            lambda days: calls.append(('summary', days)) or {})
        main(['north', '--series', '--days', '20', '--channel', '深股通'])
        main(['north', '--days', '8'])
        assert calls == [('series', 20, '深股通'), ('summary', 8)]

    def test_other_commands_still_via_dispatch(self, capsys, monkeypatch):
        """未透传增强的命令仍走 _DISPATCH 通用路径（不影响 selftest 等依赖）"""
        monkeypatch.setitem(data_fetch._DISPATCH, 'valuation',
                            lambda a: {'ok': True})
        main(['valuation', '600519'])
        assert capsys.readouterr().out.strip().startswith('{')


class TestMarketLevelNoPositional:
    def test_north_help_has_no_symbol(self, capsys):
        """market 级命令 --help 不再出现误导性 positional symbol"""
        with pytest.raises(SystemExit):
            main(['north', '--help'])
        assert '600519' not in capsys.readouterr().out

    def test_dragon_help_has_no_symbol(self, capsys):
        with pytest.raises(SystemExit):
            main(['dragon', '--help'])
        assert '600519' not in capsys.readouterr().out

    def test_kline_still_has_symbol(self, capsys):
        with pytest.raises(SystemExit):
            main(['kline', '--help'])
        assert '600519' in capsys.readouterr().out


class TestTechnicalDays:
    def test_days_reaches_impl(self, capsys, monkeypatch):
        import pandas as pd
        captured = {}

        def fake_technical(symbol, days=120):
            captured.update(symbol=symbol, days=days)
            return pd.DataFrame({'score': [80]})
        monkeypatch.setattr(data_fetch, 'get_technical', fake_technical)
        rc = main(['technical', '600519', '--days', '250'])
        assert rc in (0, None)
        assert captured == {'symbol': '600519', 'days': 250}

    def test_days_default_120(self, capsys, monkeypatch):
        import pandas as pd
        captured = {}

        def fake_technical(symbol, days=120):
            captured.update(days=days)
            return pd.DataFrame({'score': [80]})
        monkeypatch.setattr(data_fetch, 'get_technical', fake_technical)
        main(['technical', '600519'])
        assert captured['days'] == 120


class TestSkillCommandTableGuard:
    """SKILL.md 速查卡引用的 data_fetch.py 命令必须真实存在——
    防命令表漂移（文档说有、代码没有 = agent 按文档调用必失败）"""

    def _skill_commands(self):
        import re
        from pathlib import Path
        skill = (Path(__file__).resolve().parent.parent / 'SKILL.md').read_text(
            encoding='utf-8')
        return set(re.findall(r'data_fetch\.py\s+(\w+)', skill))

    def test_skill_referenced_commands_exist(self):
        referenced = self._skill_commands()
        available = set(data_fetch._DISPATCH) | {'selftest'}
        unknown = referenced - available
        assert not unknown, f'SKILL.md 引用了不存在的命令: {sorted(unknown)}'

    def test_dispatch_covers_core_commands(self):
        """核心命令清单必须全在 dispatch（防误删）"""
        core = {'valuation', 'financials', 'technical', 'profitcast',
                'reports', 'dragon', 'north', 'kline'}
        assert core <= set(data_fetch._DISPATCH)


class TestDragonAggregatePassthrough:
    """dragon 三模式 CLI 透传（跨日聚合/单日聚合/原始榜单）"""

    def test_days_routes_to_multi_day(self, capsys, monkeypatch):
        calls = []
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger_multi_day',
                            lambda days, top: calls.append(('multi', days, top)) or {})
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: calls.append(('raw', trade_date)) or {})
        main(['dragon', '--days', '3', '--top', '5'])
        assert calls == [('multi', 3, 5)]   # --days 优先，原始榜单不被调

    def test_summary_routes_with_date_and_top(self, capsys, monkeypatch):
        calls = []
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger_summary',
                            lambda trade_date=None, top=10:
                                calls.append(('summary', trade_date, top)) or {})
        main(['dragon', '--summary', '--date', '2026-06-01', '--top', '8'])
        assert calls == [('summary', '2026-06-01', 8)]

    def test_default_keeps_raw_behavior(self, capsys, monkeypatch):
        """无旗标时保持原行为：原始单日榜单（兼容不破坏）"""
        calls = []
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger_multi_day',
                            lambda days, top: calls.append('multi') or {})
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger_summary',
                            lambda trade_date=None, top=10: calls.append('summary') or {})
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: calls.append(('raw', trade_date)) or {})
        main(['dragon'])
        assert calls == [('raw', None)]

    def test_skill_quick_reference_documents_new_usage(self):
        """SKILL 速查卡必须载明新用法（与 PR#18 命令表防线同思路）"""
        skill = (Path(__file__).resolve().parent.parent / 'SKILL.md').read_text(
            encoding='utf-8')
        assert 'dragon' in skill and ('--days' in skill or '--summary' in skill)
