"""版本号一致性守口——pyproject 与 CLI --version 两处手动同步，防漂移"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _pyproject_version() -> str:
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    match = re.search(r'^version = "([^"]+)"', text, re.M)
    assert match, 'pyproject.toml 缺 version 字段'
    return match.group(1)


def _cli_version() -> str:
    text = (ROOT / 'data' / 'data_fetch.py').read_text(encoding='utf-8')
    match = re.search(r'version="data_fetch ([^"]+)"', text)
    assert match, 'data_fetch.py 缺 --version 字符串'
    return match.group(1)


def test_versions_in_sync():
    assert _pyproject_version() == _cli_version(), (
        f'版本号漂移：pyproject={_pyproject_version()} '
        f'CLI --version={_cli_version()}——发版时两处必须一起改')


def test_version_is_triple():
    """x.y.z 形式（PyPI/应用元数据都依赖）"""
    for v in (_pyproject_version(), _cli_version()):
        assert len(v.split('.')) == 3
