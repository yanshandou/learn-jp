#!/usr/bin/env python3
"""由 content/ 生成 js/content.js（window.KANA_COURSE），兼容 file:// 直接打开。

用法：
    python3 tools/build_content.py
    python3 tools/build_content.py --check
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_content import (  # noqa: E402
    ROOT,
    load_content_bundle,
    render_bundle_js,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description="构建 js/content.js")
    parser.add_argument("--root", default=str(ROOT), help="项目根目录")
    parser.add_argument("--check", action="store_true", help="只检查是否最新，不写文件")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    payload, errors, stats = load_content_bundle(root)
    if errors:
        print("内容校验失败（%d 项），未生成 js/content.js：" % len(errors))
        for item in errors:
            print(" - " + item)
        return 1
    rendered = render_bundle_js(payload)
    target = root / "js" / "content.js"
    if args.check:
        if not target.is_file():
            print("js/content.js 不存在，请运行 python3 tools/build_content.py")
            return 1
        if target.read_text(encoding="utf-8") != rendered:
            print("js/content.js 与 content/ 不同步，请运行 python3 tools/build_content.py")
            return 1
        print(
            "js/content.js 已是最新：%d 节课时，%d 个内容块，%d 道小测题。"
            % (stats["lessons"], stats["blocks"], stats["questions"])
        )
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered, encoding="utf-8")
    print(
        "已生成 js/content.js：%d 节课时，%d 个内容块，%d 道小测题。"
        % (stats["lessons"], stats["blocks"], stats["questions"])
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
