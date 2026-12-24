"""CLI 出口契约守口：main() 层的真实出口（前置拦截 / 收口后的行为不变性）。

全部不联网：前置校验在数据层之前就拦截。出口契约是 agent 调用方依赖的界面——
exit code、错误负载的 code/hint 必须稳定。
"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'data'))

import data_fetch


class TestSymbolPreCheck:
    """吃代码命令的非法代码前置拦截：无网络请求即统一负载 + rc=1

    kline / technical 在各自分支里有内联校验（valuation 等走 _DISPATCH 分支的
    统一校验，已有测试覆盖）——两条内联路径此前无守口，改坏了不会被发现。
    """

    @pytest.mark.parametrize('cmd', ['kline', 'technical'])
    def test_bad_symbol_rejected_before_any_network(self, capsys, cmd):
        with pytest.raises(SystemExit) as e:
            data_fetch.main([cmd, 'XYZ'])
        assert e.value.code == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload['error']['code'] == 'invalid_symbol'
        assert 'XYZ' in payload['error']['message']
        assert payload['error']['hint']

    def test_valid_bs_code_passes_the_inline_gate(self, capsys, monkeypatch):
        """合法 baostock 代码过闸进入 kline 分支（mock 数据层，零网络）。

        kline 不走 _DISPATCH——分支内直接调 get_kline，mock 必须打在它身上。
        """
        import pandas as pd

        monkeypatch.setattr(
            data_fetch, 'get_kline',
            lambda a, start=None, end=None, adjust=None: pd.DataFrame(
                {'close': [1.0]}, index=pd.Index([a], name='date')))
        data_fetch.main(['kline', 'sh600519'])   # 过闸：不抛 SystemExit
        assert 'sh600519' in capsys.readouterr().out


class TestUnknownCommandPath:
    def test_argparse_intercepts_before_dispatch(self, capsys):
        """未知命令被 argparse choices 上游拦截：rc=2，usage 落在 stderr——
        dispatch 内的 unknown_command 负载分支实际不可达（收口时移除）"""
        with pytest.raises(SystemExit) as e:
            data_fetch.main(['definitely-not-a-command'])
        assert e.value.code == 2
        err = capsys.readouterr().err
        assert 'invalid choice' in err

