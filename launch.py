"""适配层启动器：先打补丁，再执行三月七小助手原入口。"""

from __future__ import annotations

import argparse
import os
import runpy
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="用分辨率适配层启动 March7thAssistant",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python launch.py --entry app\n"
               "  python launch.py --entry main -- full\n"
               "  python launch.py --m7a-dir D:\\March7thAssistant --entry app\n",
    )
    parser.add_argument(
        "--m7a-dir",
        default=None,
        help="三月七小助手根目录，默认是当前目录",
    )
    parser.add_argument(
        "--entry",
        default="auto",
        choices=("auto", "app", "main", "dynamic_guide"),
        help="启动哪个入口，auto 表示优先 app.py",
    )
    parser.add_argument(
        "passthrough",
        nargs=argparse.REMAINDER,
        help="透传给原入口的参数，用 -- 分隔",
    )
    args = parser.parse_args()

    here = Path(__file__).resolve().parent
    m7a_dir = Path(args.m7a_dir).resolve() if args.m7a_dir else Path.cwd().resolve()
    if not (m7a_dir / "main.py").is_file():
        print(f"[m7a-adapter] 找不到小助手目录：{m7a_dir}（目录下应有 main.py）", file=sys.stderr)
        return 2

    entry_name = args.entry
    if entry_name == "auto":
        entry_name = "app" if (m7a_dir / "app.py").is_file() else "main"
    entry = m7a_dir / f"{entry_name}.py"
    if not entry.is_file():
        print(f"[m7a-adapter] 入口不存在：{entry}", file=sys.stderr)
        return 2

    # 原项目大量使用相对路径（assets/...），必须切到项目根目录。
    os.chdir(m7a_dir)
    for path in (m7a_dir, here):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))

    from adapter import install

    install()

    passthrough = list(args.passthrough)
    if passthrough and passthrough[0] == "--":
        passthrough = passthrough[1:]
    sys.argv = [str(entry), *passthrough]
    runpy.run_path(str(entry), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
