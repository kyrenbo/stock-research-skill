"""framework/ 方法论文档索引生成器 + 交叉引用断链检测（docs/framework-index 约定）

索引描述取文档标题（无标题则首个非空行）。断链规则：framework/*.md
正文中以反引号引用的仓库内路径（`framework/xxx.md` / `xxx.md` /
`pipeline/xxx.py`）目标必须存在；尚未撰写的文档用「`xxx.md`（待写）」
显式标注豁免——保住 roadmap 信息，又不让断链静默腐烂。未来补写文档
后删掉（待写）标记即可。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 仓库内文档/模块引用：反引号包住，以 .md / .py 结尾（不含 http 外链）
DOC_REF_RE = re.compile(r'`((?:[\w\-]+/)*[\w\-]+\.(?:md|py))`')
PENDING_MARK = '（待写）'


def _resolve(root: Path, rel: str) -> Path | None:
    """解析引用目标：仓库根相对路径优先，其次 framework/ 同目录短名"""
    direct = root / rel
    if direct.exists():
        return direct
    sibling = root / 'framework' / rel
    if sibling.exists():
        return sibling
    return None


def find_broken_links(root: Path | None = None) -> list[str]:
    """返回断链清单（不含待写豁免）；无断链返回空表。root 可注入（测试用）"""
    root = root or ROOT
    broken = []
    for f in sorted(root.glob('framework/*.md')):
        text = f.read_text(encoding='utf-8')
        for match in DOC_REF_RE.finditer(text):
            rel = match.group(1)
            if rel.startswith(('http://', 'https://')):
                continue
            # 豁免：引用后紧跟（待写）标记——含「（待写，备注）」变体
            tail = text[match.end():match.end() + len(PENDING_MARK) + 20]
            if tail.startswith('（待写'):
                continue
            if _resolve(root, rel) is None:
                broken.append(f'{f.name}: 引用不存在的 `{rel}`')
    return broken


def build_index_lines(root: Path | None = None) -> list[str]:
    root = root or ROOT
    docs = sorted(root.glob('framework/*.md'))
    lines = ['# 方法论文档索引\n',
             '> 由 docs/generate_index.py 自动生成——新增/改名文档后运行该脚本同步。\n']
    for f in docs:
        first = ''
        for line in f.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line and not line.startswith('#'):
                first = line
                break
            if line.startswith('#'):
                first = line.lstrip('# ')
                break
        rel = f.relative_to(root).as_posix()
        lines.append(f'- [`{rel}`]({rel}) — {first[:60]}')
    return lines


def main() -> int:
    # Windows 控制台默认 cp1252/GBK，输出中文清单会 UnicodeEncodeError
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')

    lines = build_index_lines()
    out = ROOT / 'framework' / 'INDEX.md'
    # write_bytes 而非 write_text(newline=)：后者是 py3.10 新增参数，3.9 无此 kwarg
    out.write_bytes(('\n'.join(lines) + '\n').encode('utf-8'))
    print(f'INDEX.md 生成：{len(lines) - 2} 个文档')

    broken = find_broken_links()
    if broken:
        print(f'\n断链 {len(broken)} 处（引用了不存在的文档）：')
        for b in broken:
            print(f'  - {b}')
        print('\n未撰写的文档请用「`路径.md`（待写）」标注豁免；已写完请删除该标记。')
        return 1
    print('交叉引用零断链')
    return 0


if __name__ == '__main__':
    sys.exit(main())
