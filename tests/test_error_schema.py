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
