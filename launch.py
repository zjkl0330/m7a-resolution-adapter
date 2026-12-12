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
        "--ocr-url",
        default=None,
        help="远程 OCR 服务地址，例如 http://192.168.1.23:8080/ocr；设置后电脑不再本地推理",
    )
    parser.add_argument(
        "--ocr-mode",
        default=None,
        choices=("local", "auto", "remote"),
        help="local=本地，auto=远程优先失败回退，remote=远程失败不回退",
    )
    parser.add_argument(
        "--ocr-timeout",
        default=None,
        help="远程 OCR 超时秒数，默认 15",
    )
    parser.add_argument(
        "--ocr-max-side",
        default=None,
        help="发送前把图片最长边缩到此像素，0 表示不缩，默认 0",
    )
    parser.add_argument(
        "passthrough",
        nargs=argparse.REMAINDER,
        help="透传给原入口的参数，用 -- 分隔",
    )
    args = parser.parse_args()

    if args.ocr_url:
        os.environ["M7A_OCR_URL"] = args.ocr_url
    if args.ocr_mode:
        os.environ["M7A_OCR_MODE"] = args.ocr_mode
    if args.ocr_timeout:
        os.environ["M7A_OCR_TIMEOUT"] = args.ocr_timeout
    if args.ocr_max_side:
        os.environ["M7A_OCR_MAX_SIDE"] = args.ocr_max_side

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
