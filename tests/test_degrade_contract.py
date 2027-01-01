"""akshare 系数据函数的降级契约：失败必须返回结构化负载 + WebSearch fallback 指引，
绝不抛异常中断调用方。mock _ak_call 抛错来验证（零网络）。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'data'))

import data_fetch


@pytest.fixture
def ak_broken(monkeypatch):
    """让 akshare 层一律抛连接类异常（模拟被封/接口变更）"""
    def boom(*a, **k):
        raise ConnectionError("('Connection aborted.', RemoteDisconnected())")
    monkeypatch.setattr(data_fetch, '_ak_call', boom)


class TestDegradeContract:
    """错误负载必须含 error/detail/fallback 三件套（fallback 是 agent 的替代路径指引）"""

    @pytest.mark.parametrize('fn,args', [
        (data_fetch.get_fund_flow, ('600519',)),
        (data_fetch.get_dragon_tiger, (None,)),
        (data_fetch.get_research_reports, ('600519',)),
    ])
    def test_error_payload_has_websearch_fallback(self, ak_broken, capsys, fn, args):
        payload = fn(*args)
        assert payload.get('error'), '失败必须带 error 标注'
        assert payload.get('fallback'), 'akshare 系失败必须给 WebSearch 替代路径'
        assert '数据不可得' in str(payload.get('error', '')) or payload.get('fallback')

    def test_fund_flow_error_payload_shape(self, capsys, ak_broken):
        data_fetch.main(['fundflow', '600519'])
        import json
        out = capsys.readouterr().out
        payload = json.loads(out[:out.rindex('}') + 1])
        assert payload['code'] == '600519'
        assert 'akshare' in payload['error']
        assert payload['fallback'].startswith('用 WebSearch')


class TestLiveStatusDoc:
    """实测状态表与代码现状不漂移：表里登记的命令必须在 dispatch 里"""

    def test_status_table_commands_exist(self):
        text = (Path(data_fetch.__file__).resolve().parent / 'data_sources.md').read_text(encoding='utf-8')
        import re
        table_cmds = set(re.findall(r'^\| `(\w+)` \|(?!—)', text, re.M))
        assert table_cmds, '实测状态表未解析到命令行'
        missing = [c for c in table_cmds if c not in data_fetch._DISPATCH
                   and c != 'selftest']
        assert not missing, f'实测状态表登记了已下线命令: {missing}'
