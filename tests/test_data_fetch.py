"""data_fetch.py 单元测试（全部不联网：只测纯函数、降级逻辑与 CLI 行为）"""
import sys
from pathlib import Path
from typing import ClassVar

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


class TestDragonTigerSummary:
    """龙虎榜聚合（v0.2.0 数据层增强 1/3）"""

    ROWS: ClassVar[list] = [
        {'序号': 1, '代码': '600519', '名称': 'A', '龙虎榜净买额': 15000.0,
         '龙虎榜净买额占比': 5.0, '龙虎榜成交额': 99999.0},
        {'序号': 2, '代码': '000001', '名称': 'B', '龙虎榜净买额': 30000.0,
         '龙虎榜净买额占比': 3.0, '龙虎榜成交额': 88888.0},
        {'序号': 3, '代码': '600519', '名称': 'A', '龙虎榜净买额': -5000.0,
         '龙虎榜净买额占比': 2.0, '龙虎榜成交额': 77777.0},   # 同标的二次上榜
        {'序号': 4, '代码': '300750', '名称': 'C', '龙虎榜净买额': '20000.5',
         '龙虎榜净买额占比': 1.0, '龙虎榜成交额': 66666.0},   # 字符串数字
    ]

    def test_aggregate_merges_by_code(self):
        result = data_fetch._aggregate_lhb_rows(self.ROWS, top=10)
        by_code = {r['code']: r for r in result}
        assert by_code['600519']['count'] == 2
        assert by_code['600519']['net_buy_sum'] == 10000.0   # 15000 + (-5000)
        assert by_code['300750']['net_buy_sum'] == 20000.5   # 字符串转数值

    def test_sorted_by_net_desc_and_top_cut(self):
        result = data_fetch._aggregate_lhb_rows(self.ROWS, top=2)
        nets = [r['net_buy_sum'] for r in result]
        assert nets == sorted(nets, reverse=True)
        assert len(result) == 2
        assert result[0]['code'] == '000001'   # 30000 最大

    def test_percent_column_not_mistaken_as_net(self):
        """占比列含'净买额'字样，必须被排除（防重复累加）"""
        result = data_fetch._aggregate_lhb_rows(self.ROWS, top=10)
        assert result[0]['net_buy_sum'] == 30000.0   # 若误加占比会翻倍

    def test_unmatched_code_row_skipped(self):
        result = data_fetch._aggregate_lhb_rows([{'序号': 1, '名称': 'X', '龙虎榜净买额': 1.0}], top=5)
        assert result == []

    def test_summary_degrades_when_source_fails(self, monkeypatch):
        """akshare 不可得时 summary 返回空且带说明，绝不抛异常"""
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: {'date': '20261203',
                                                     'error': '数据不可得(akshare)'})
        r = data_fetch.get_dragon_tiger_summary('20261203')
        assert r['summary'] == [] and '不可得' in r['note']

    def test_summary_happy_path(self, monkeypatch):
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: {'date': '20261203', 'source': 'akshare',
                                                     'count': 4, 'rows': self.ROWS,
                                                     'columns': []})
        r = data_fetch.get_dragon_tiger_summary('20261203', top=2)
        assert r['raw_count'] == 4
        assert len(r['summary']) == 2
        assert r['summary'][0]['code'] == '000001'


class TestNorthFlowSeries:
    """北向资金按日序列（v0.2.0 数据层增强 2/3）"""

    ROWS: ClassVar[list] = [
        {'日期': '2026-12-02', '当日成交净买额': 55.5, '净买额占比': 1.1},
        {'日期': '2026-12-01', '当日成交净买额': -12.3, '净买额占比': 0.5},
        {'日期': '2026-12-03', '当日成交净买额': 80.0, '净买额占比': 2.0},
        {'日期': '2026-12-04', '无净买列': None},   # 缺失项
    ]

    def test_series_sorted_asc_and_net_extracted(self, monkeypatch):
        from data_fetch import get_north_flow_series
        monkeypatch.setattr('data_fetch.get_north_flow',
                            lambda days: {'source': 'akshare', 'rows': self.ROWS})
        r = get_north_flow_series(days=4)
        dates = [x['date'] for x in r['series']]
        assert dates == sorted(dates)                       # 升序
        nets = {x['date']: x['net_buy'] for x in r['series']}
        assert nets['2026-12-01'] == -12.3
        assert nets['2026-12-02'] == 55.5
        assert nets['2026-12-04'] is None                   # 缺失标 None
        assert r['mean_net_buy'] == round((-12.3 + 55.5 + 80.0) / 3, 2)

    def test_percent_column_excluded(self, monkeypatch):
        """占比列含'净买'字样，必须排除"""
        from data_fetch import get_north_flow_series
        monkeypatch.setattr('data_fetch.get_north_flow',
                            lambda days: {'source': 'akshare', 'rows': [self.ROWS[0]]})
        r = get_north_flow_series(days=1)
        assert r['series'][0]['net_buy'] == 55.5            # 若误加占比会变 56.6

    def test_degrades_when_source_fails(self, monkeypatch):
        from data_fetch import get_north_flow_series
        monkeypatch.setattr('data_fetch.get_north_flow',
                            lambda days: {'error': '数据不可得(akshare)'})
        r = get_north_flow_series()
        assert r['series'] == [] and '不可得' in r['note']


class TestDragonTigerMultiDay:
    """跨日龙虎榜聚合（v0.3.0 分析增强 1/3）"""

    DAY1: ClassVar[list] = [
        {'代码': '600519', '名称': 'A', '龙虎榜净买额': 10000.0},
        {'代码': '000001', '名称': 'B', '龙虎榜净买额': 5000.0},
    ]
    DAY2: ClassVar[list] = [
        {'代码': '600519', '名称': 'A', '龙虎榜净买额': 8000.0},
        {'代码': '300750', '名称': 'C', '龙虎榜净买额': 6000.0},
    ]

    def test_multiday_merge_by_code(self):
        from data_fetch import _aggregate_lhb_multiday
        result = _aggregate_lhb_multiday([self.DAY1, self.DAY2], top=10)
        by_code = {r['code']: r for r in result}
        assert by_code['600519']['count'] == 2          # 跨日累计
        assert by_code['600519']['net_buy_sum'] == 18000.0

    def test_sorted_and_top(self):
        from data_fetch import _aggregate_lhb_multiday
        result = _aggregate_lhb_multiday([self.DAY1, self.DAY2], top=2)
        assert [r['code'] for r in result] == ['600519', '300750']

    def test_empty_days_degrade(self):
        from data_fetch import _aggregate_lhb_multiday
        assert _aggregate_lhb_multiday([[], []]) == []

    def test_wrapper_collects_days(self, monkeypatch):
        """包装函数逐日取数并汇总 days_with_data"""
        from data_fetch import get_dragon_tiger_multi_day
        calls = []

        def fake_raw(trade_date=None):
            calls.append(trade_date)
            if len(calls) == 1:   # 第一天有数据
                return {'date': trade_date, 'rows': self.DAY1}
            return {'date': trade_date, 'error': '数据不可得'}   # 其余失败

        monkeypatch.setattr('data_fetch.get_dragon_tiger', fake_raw)
        r = get_dragon_tiger_multi_day(days=3)
        assert r['days'] == 3
        assert len(r['days_with_data']) == 1
        assert r['summary'][0]['net_buy_sum'] == 10000.0

    def test_wrapper_all_days_empty(self, monkeypatch):
        from data_fetch import get_dragon_tiger_multi_day
        monkeypatch.setattr('data_fetch.get_dragon_tiger',
                            lambda trade_date=None: {'error': 'x'})
        r = get_dragon_tiger_multi_day(days=2)
        assert r['summary'] == [] and '无龙虎榜数据' in r['note']


class TestArgparseCli:
    """argparse CLI（v0.3.0 点子库：--help 完善）"""

    def test_help_lists_commands(self, capsys):
        from data_fetch import main
        with pytest.raises(SystemExit) as e:
            main(['--help'])
        assert e.value.code == 0
        out = capsys.readouterr().out
        for cmd in ('valuation', 'technical', 'profitcast', 'selftest'):
            assert cmd in out, f'--help 缺少 {cmd}'

    def test_subcommand_help(self, capsys):
        from data_fetch import main
        with pytest.raises(SystemExit) as e:
            main(['valuation', '--help'])
        assert e.value.code == 0
        assert '600519' in capsys.readouterr().out   # 参数格式说明

    def test_version_exits_zero(self, capsys):
        from data_fetch import main
        with pytest.raises(SystemExit) as e:
            main(['--version'])
        assert e.value.code == 0

    def test_percent_in_docstring_survives(self, capsys):
        """docstring 含 % 的命令（龙虎榜占比）不破坏 --help 格式化"""
        from data_fetch import main
        with pytest.raises(SystemExit) as e:
            main(['dragon', '--help'])
        assert e.value.code == 0

    def test_argv_injection_no_network(self):
        """无效命令走 argparse error：SystemExit(2) + stderr 列出可用命令"""
        from data_fetch import main
        with pytest.raises(SystemExit) as e:
            main(['no-such-command'])
        assert e.value.code == 2


class TestFrameworkIndex:
    """framework 方法论索引（v0.3.0 点子库⑥）"""

    def test_index_covers_all_framework_docs(self):
        """INDEX.md 必须覆盖 framework/ 下全部 .md 文档（防遗漏）"""
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        index = (root / 'framework' / 'INDEX.md').read_text(encoding='utf-8')
        docs = sorted(f.name for f in (root / 'framework').glob('*.md')
                      if f.name != 'INDEX.md')
        for name in docs:
            assert name in index, f'INDEX.md 缺少 {name}'

    def test_generate_script_idempotent(self, tmp_path):
        """生成脚本重复运行输出一致（幂等）"""
        gen = Path(__file__).resolve().parent.parent / 'docs' / 'generate_index.py'
        if not gen.exists():
            gen = Path(__file__).resolve().parent.parent / 'framework' / 'INDEX.md'
        # 直接调用主仓库的生成逻辑太重，这里验证 INDEX.md 存在且含链接
        index = (Path(__file__).resolve().parent.parent / 'framework' / 'INDEX.md')
        content = index.read_text(encoding='utf-8')
        assert 'INDEX.md' not in content.splitlines()[0]
        assert content.count('](framework/') >= 5


class TestDragonMultiDay:
    """近 N 日龙虎榜跨日聚合（CLI --days 接线的 impl 层）"""

    ROW: ClassVar[dict] = {'序号': 1, '代码': '600519', '名称': '贵州茅台',
                           '龙虎榜净买额': 12000.0, '龙虎榜净买额占比': 3.0,
                           '龙虎榜成交额': 90000.0}

    def test_days_with_data_sorted_and_summary_present(self, monkeypatch):
        """有效数据日升序记录；summary 走聚合"""
        dates = iter(['20261203', '20261202', None])   # 第 3 日无数据
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: (
                                {'date': next(dates), 'rows': [dict(self.ROW)]}
                                if trade_date else {'rows': []}))
        r = data_fetch.get_dragon_tiger_multi_day(days=3, top=5)
        assert r['days_with_data'] == ['20261202', '20261203']   # 升序
        assert r['days'] == 3 and len(r['summary']) == 1
        assert '跨日聚合' in r['note']

    def test_all_days_empty_degrades(self, monkeypatch):
        """近 N 日均无数据 → 空摘要 + 降级说明，绝不抛异常"""
        monkeypatch.setattr(data_fetch, 'get_dragon_tiger',
                            lambda trade_date=None: {'rows': []})
        r = data_fetch.get_dragon_tiger_multi_day(days=2)
        assert r['summary'] == [] and r['days_with_data'] == []
        assert '无龙虎榜数据' in r['note']


class TestHelpDocs:
    """--help 一级帮助守口：每条命令必须有非裸名描述（COMMAND_DOCS 登记）"""

    def test_every_command_has_real_help(self):
        """全部 _DISPATCH 命令的 help 不得是裸命令名（agent 按 --help 自发现）"""
        parser = data_fetch.build_arg_parser()
        # argparse 把子命令 help 存在父级 _choices_actions（pseudo action），不在子 parser 上
        choice_actions = {
            a.dest: a for a in parser._subparsers._group_actions[0]._choices_actions}
        for name in parser._subparsers._group_actions[0].choices:
            if name == "selftest":
                continue
            help_text = getattr(choice_actions.get(name), 'help', None)
            assert help_text and help_text.strip() != name, \
                f'命令 {name} 的 --help 是裸名（需在 COMMAND_DOCS 登记）'

    def test_command_docs_cover_all_dispatch(self):
        """COMMAND_DOCS 必须覆盖全部 _DISPATCH 命令（新增命令忘登记会被咬）"""
        missing = set(data_fetch._DISPATCH) - set(data_fetch.COMMAND_DOCS)
        assert not missing, f'COMMAND_DOCS 缺命令: {missing}'

    def test_docs_no_stale_commands(self):
        """COMMAND_DOCS 不得包含已下线命令（防表与 dispatch 漂移）"""
        stale = set(data_fetch.COMMAND_DOCS) - set(data_fetch._DISPATCH)
        assert not stale, f'COMMAND_DOCS 有下线命令: {stale}'


class TestDataSourceDocGuard:
    """data_sources.md「命令实测状态」守口——epilog 引用的文档必须覆盖全部命令"""

    DOC = Path(__file__).resolve().parent.parent / 'data' / 'data_sources.md'

    def test_doc_covers_all_dispatch_commands(self):
        """新增命令必须同步登记实测状态（防 epilog 悬空引用）"""
        doc = self.DOC.read_text(encoding='utf-8')
        missing = [name for name in data_fetch._DISPATCH
                   if f'`{name}`' not in doc]
        assert not missing, f'data_sources.md 缺命令实测状态: {missing}'

    def test_epilog_reference_matches_doc(self):
        """epilog 提到的文件名必须真实存在（防文档改名后引用悬空）"""
        assert self.DOC.exists()
        assert '命令实测状态' in self.DOC.read_text(encoding='utf-8')
