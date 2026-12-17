"""CLI: python -m jlc_preflight check <gerber.zip|dir> [--bom] [--cpl]"""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .checker import FAIL, PreflightError, run_check, write_order_package
from .report import render_html, render_json, render_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jlc-preflight",
        description="嘉立创打板前检查：本地检查 Gerber/BOM/CPL，不上传任何文件。",
        epilog="示例：\n"
               "  jlc-preflight check board.zip\n"
               "  jlc-preflight check board.zip --bom bom.csv --cpl cpl.csv\n"
               "  jlc-preflight check ./gerber-folder --html report.html\n"
               "  jlc-preflight check board.zip --bom bom.csv --cpl cpl.csv --pack order.zip\n"
               "退出码：0 = 无必改项，1 = 有必改项，2 = 输入错误。",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version=f"jlc-preflight {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="检查 Gerber 压缩包或文件夹")
    chk.add_argument("path", help="Gerber .zip 文件或包含 Gerber 的文件夹")
    chk.add_argument("--bom", help="BOM 文件（CSV/XLSX），包内有 BOM 时可省略")
    chk.add_argument("--cpl", help="坐标/CPL 文件（CSV/XLSX）")
    chk.add_argument("--html", metavar="FILE", help="另存一份 HTML 报告卡")
    chk.add_argument("--json", action="store_true", help="输出 JSON（适合脚本/CI）")
    chk.add_argument("--pack", metavar="FILE", help="生成本地整理的下单包 zip（Gerber/BOM/CPL/说明）")
    args = parser.parse_args(argv)

    try:
        report = run_check(args.path, bom_path=args.bom, cpl_path=args.cpl)
    except FileNotFoundError as e:
        print(f"找不到文件：{e.filename or e}", file=sys.stderr)
        return 2
    except PreflightError as e:
        print(f"输入错误：{e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"读取失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 2

    print(render_json(report) if args.json else render_text(report))
    if args.html:
        try:
            with open(args.html, "w", encoding="utf-8") as fh:
                fh.write(render_html(report))
        except OSError as e:
            print(f"HTML 报告写入失败：{e}", file=sys.stderr)
            return 2
        print(f"\nHTML 报告已保存：{args.html}", file=sys.stderr)
    if args.pack:
        try:
            write_order_package(args.pack, args.path, report,
                                bom_path=args.bom, cpl_path=args.cpl)
        except (OSError, PreflightError) as e:
            print(f"下单包写入失败：{e}", file=sys.stderr)
            return 2
        print(f"\n本地下单包已保存：{args.pack}", file=sys.stderr)
    return 1 if any(f.level == FAIL for f in report.findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
