"""framework 索引与交叉引用断链检测测试（tmp 注入 + 真仓守口）"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'docs'))

import generate_index


def _mk_repo(tmp_path, framework_files: dict[str, str]):
    fw = tmp_path / 'framework'
    fw.mkdir()
    for name, content in framework_files.items():
        (fw / name).write_text(content, encoding='utf-8')
    return tmp_path


class TestFindBrokenLinks:
    def test_broken_ref_detected(self, tmp_path):
        root = _mk_repo(tmp_path, {'a.md': '# A\n见 `framework/ghost.md`'})
        broken = generate_index.find_broken_links(root)
        assert len(broken) == 1 and 'ghost.md' in broken[0]

    def test_pending_mark_exempt(self, tmp_path):
        root = _mk_repo(tmp_path, {'a.md': '# A\n见 `framework/ghost.md`（待写）'})
        assert generate_index.find_broken_links(root) == []

    def test_pending_mark_with_note_exempt(self, tmp_path):
        root = _mk_repo(tmp_path, {'a.md': '# A\n见 `framework/ghost.md`（待写，宏观闸门）'})
        assert generate_index.find_broken_links(root) == []

    def test_sibling_short_name_resolved(self, tmp_path):
        """同目录短名引用（`b.md`）解析到 framework/b.md"""
        root = _mk_repo(tmp_path, {'a.md': '# A\n见 `b.md`', 'b.md': '# B\n正文'})
        assert generate_index.find_broken_links(root) == []

    def test_repo_root_relative_resolved(self, tmp_path):
        root = _mk_repo(tmp_path, {'a.md': '# A\n见 `pipeline/step.md`'})
        (root / 'pipeline').mkdir()
        (root / 'pipeline' / 'step.md').write_text('# P', encoding='utf-8')
        assert generate_index.find_broken_links(root) == []

    def test_real_repo_zero_broken(self):
        """真仓守口：framework/ 全部交叉引用要么存在、要么显式（待写）"""
        assert generate_index.find_broken_links() == []


class TestBuildIndex:
    def test_lines_format(self, tmp_path):
        root = _mk_repo(tmp_path, {'x.md': '# X 框架\n首行描述'})
        lines = generate_index.build_index_lines(root)
        assert lines[0].startswith('# 方法论文档索引')
        assert '- [`framework/x.md`](framework/x.md) — X 框架' in lines[-1]

    @pytest.mark.parametrize('content,desc_in_first', [('# T 框架\n正文', 'T 框架')])
    def test_description_takes_heading_first(self, tmp_path, content, desc_in_first):
        """描述取标题（无标题才落到首个非空行）"""
        root = _mk_repo(tmp_path, {'d.md': content})
        assert desc_in_first in generate_index.build_index_lines(root)[-1]
