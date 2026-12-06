"""framework/ 方法论文档索引生成器（docs/framework-index 约定）"""
from pathlib import Path


def main():
    docs = sorted(Path(__file__).resolve().parent.parent.glob('framework/*.md'))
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
        rel = f.as_posix()
        lines.append(f'- [`{rel}`]({rel}) — {first[:60]}')
    out = Path(__file__).resolve().parent.parent / 'framework' / 'INDEX.md'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    print(f'INDEX.md 生成：{len(docs)} 个文档')


if __name__ == '__main__':
    main()
