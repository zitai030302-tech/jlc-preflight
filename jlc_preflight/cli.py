"""CLI: python -m jlc_preflight check <gerber.zip|dir> [--bom] [--cpl]"""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .checker import FAIL, PreflightError, run_check, write_order_package
from .report import render_html, render_json, render_text
from .panel import panelize_zip
from .impedance import PRESETS, calculate as calculate_impedance, recommend_width
from .diff import diff_archives, render_diff_text
from .kicad import export_kicad_dru, export_altium_summary
from .bomcpl import parse_bom, cleaned_bom_csv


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
    chk.add_argument("--profile", default="jlc", help="规则档案：jlc、hq、pcbway 或 JSON 文件（默认 jlc）")
    chk.add_argument("--html", metavar="FILE", help="另存一份 HTML 报告卡")
    chk.add_argument("--json", action="store_true", help="输出 JSON（适合脚本/CI）")
    chk.add_argument("--pack", metavar="FILE", help="生成本地整理的下单包 zip（Gerber/BOM/CPL/说明）")
    chk.add_argument("--panel", metavar="CxR", help="直接生成拼板，例如 2x2")
    chk.add_argument("--panel-gap", type=float, default=2.0, metavar="MM", help="拼板板间隙（默认 2mm）")
    chk.add_argument("--panel-style", choices=("mousebite", "vcut"), default="mousebite", help="拼板方式")
    chk.add_argument("--panel-rails", action="store_true", help="启用上下左右各 5mm 工艺边")
    chk.add_argument("--panel-tool-holes", action="store_true", help="工艺边四角加入 3.2mm NPTH 工具孔")
    chk.add_argument("--panel-fiducials", action="store_true", help="工艺边加入 1mm 光学点及 2mm 阻焊开窗")
    chk.add_argument("--panel-tab-width", type=float, default=0.1, metavar="MM", help="邮票孔连接桥宽度")
    chk.add_argument("--layer-role", action="append", metavar="文件名=角色",
                     help="覆盖图层识别，可重复，例如 top.gbr=顶层铜 或 silk.gbr=顶丝印")
    chk.add_argument("-o", "--output", metavar="FILE", help="拼板输出 zip（配合 --panel）")
    imp = sub.add_parser("impedance", help="近似计算微带线阻抗（参考值）")
    imp.add_argument("--stackup", choices=sorted(PRESETS), default="4layer_1.6mm", help="叠层预设")
    imp.add_argument("--width", type=float, default=0.2, metavar="MM", help="线宽（默认 0.2mm）")
    imp.add_argument("--spacing", type=float, default=0.2, metavar="MM", help="差分线距（默认 0.2mm）")
    imp.add_argument("--target", type=float, metavar="OHM", help="目标阻抗，输出反推线宽")
    imp.add_argument("--differential", action="store_true", help="按差分阻抗计算")
    imp.add_argument("--json", action="store_true", help="输出 JSON")
    dif = sub.add_parser("diff", help="对比两个 Gerber/BOM/CPL 版本（本地）")
    dif.add_argument("old", help="旧版 zip/文件夹")
    dif.add_argument("new", help="新版 zip/文件夹")
    dif.add_argument("--json", action="store_true", help="输出 JSON")
    rules = sub.add_parser("rules", help="导出 KiCad/Altium 规则摘要")
    rules.add_argument("--format", choices=("kicad", "altium"), required=True, help="输出格式")
    rules.add_argument("-o", "--output", required=True, metavar="FILE", help="输出文件")
    rules.add_argument("--profile", default="jlc", help="规则档案：jlc、hq、pcbway 或 JSON 文件")
    bomcmd = sub.add_parser("bom", help="导出清理合并后的 BOM CSV（本地）")
    bomcmd.add_argument("input", help="输入 BOM CSV/XLSX")
    bomcmd.add_argument("-o", "--output", required=True, metavar="FILE", help="清理后的 CSV 输出文件")
    # Panelization is also available as a standalone command so students can
    # generate a board archive without first running a report.
    pnl = sub.add_parser("panel", help="自动拼板并生成新的 Gerber zip")
    pnl.add_argument("path", help="原始 Gerber .zip 文件或文件夹")
    pnl.add_argument("--panel", required=True, metavar="CxR", help="阵列，例如 2x2")
    pnl.add_argument("--panel-gap", type=float, default=2.0, metavar="MM", help="板间隙（默认 2mm）")
    pnl.add_argument("--panel-style", choices=("mousebite", "vcut"), default="mousebite", help="拼板方式")
    pnl.add_argument("--panel-rails", action="store_true", help="启用上下左右各 5mm 工艺边")
    pnl.add_argument("--panel-tool-holes", action="store_true", help="工艺边四角加入 3.2mm NPTH 工具孔")
    pnl.add_argument("--panel-fiducials", action="store_true", help="工艺边加入 1mm 光学点及 2mm 阻焊开窗")
    pnl.add_argument("--panel-tab-width", type=float, default=0.1, metavar="MM", help="邮票孔连接桥宽度")
    pnl.add_argument("-o", "--output", required=True, metavar="FILE", help="输出拼板 Gerber zip")
    args = parser.parse_args(argv)

    if args.command == "impedance":
        try:
            result = calculate_impedance(args.width, args.spacing, args.stackup, args.differential)
            if args.target is not None:
                result["recommendation"] = recommend_width(args.target, args.stackup, args.differential, args.spacing)
            import json
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else
                  "阻抗约 %.2fΩ（线宽 %.4fmm，%s）\n%s" %
                  (result["impedance_ohms"], args.width, "差分" if args.differential else "单端",
                   ("建议目标 %.1fΩ 线宽 %.4fmm" % (args.target, result["recommendation"]["width_mm"]) if args.target is not None else "参考值，以嘉立创阻抗计算器/下单页为准")))
            return 0
        except (ValueError, KeyError) as e:
            print(f"阻抗计算失败：{e}", file=sys.stderr); return 2

    if args.command == "rules":
        try:
            content = export_kicad_dru(args.profile) if args.format == "kicad" else export_altium_summary(args.profile)
            with open(args.output, "w", encoding="utf-8") as fh:
                fh.write(content)
            print(f"规则文件已保存：{args.output}")
            return 0
        except (OSError, ValueError) as e:
            print(f"规则导出失败：{e}", file=sys.stderr)
            return 2

    if args.command == "bom":
        try:
            with open(args.input, "rb") as fh:
                info = parse_bom(args.input, fh.read())
            with open(args.output, "w", encoding="utf-8-sig", newline="") as fh:
                fh.write(cleaned_bom_csv(info))
            print(f"清理 BOM 已保存：{args.output}")
            return 0
        except (OSError, ValueError) as e:
            print(f"BOM 清理失败：{e}", file=sys.stderr)
            return 2

    if args.command == "diff":
        try:
            result = diff_archives(args.old, args.new)
            if args.json:
                import json; print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(render_diff_text(result))
            return 0
        except (FileNotFoundError, ValueError) as e:
            print(f"版本对比失败：{e}", file=sys.stderr); return 2

    if args.command == "check" and args.panel:
        try:
            m = __import__("re").fullmatch(r"(\d+)x(\d+)", args.panel.lower().strip())
            if not m or not args.output:
                raise ValueError("--panel 应写成 CxR，并使用 -o 指定输出 zip")
            result = panelize_zip(args.path, args.output, int(m.group(1)), int(m.group(2)), args.panel_gap, args.panel_style,
                                  rails=args.panel_rails, tool_holes=args.panel_tool_holes,
                                  fiducials=args.panel_fiducials, tab_width_mm=args.panel_tab_width)
            print(f"拼板完成：{args.output}（{result.width_mm:.2f}×{result.height_mm:.2f}mm，{result.drill_holes} 个孔）")
            for warning in result.warnings:
                print(f"提醒：{warning}", file=sys.stderr)
            return 0
        except FileNotFoundError as e:
            print(f"找不到文件：{e.filename or e}", file=sys.stderr)
            return 2
        except Exception as e:
            print(f"拼板失败：{e}", file=sys.stderr)
            return 2

    if args.command == "panel":
        try:
            m = __import__("re").fullmatch(r"(\d+)x(\d+)", args.panel.lower().strip())
            if not m:
                raise ValueError("--panel 应写成 CxR，例如 2x2")
            result = panelize_zip(args.path, args.output, int(m.group(1)), int(m.group(2)),
                                  args.panel_gap, args.panel_style,
                                  rails=args.panel_rails, tool_holes=args.panel_tool_holes,
                                  fiducials=args.panel_fiducials, tab_width_mm=args.panel_tab_width)
            print(f"拼板完成：{args.output}（{result.width_mm:.2f}×{result.height_mm:.2f}mm，{result.drill_holes} 个孔）")
            for warning in result.warnings:
                print(f"提醒：{warning}", file=sys.stderr)
            return 0
        except FileNotFoundError as e:
            print(f"找不到文件：{e.filename or e}", file=sys.stderr)
            return 2
        except Exception as e:
            print(f"拼板失败：{e}", file=sys.stderr)
            return 2

    layer_roles = None
    if getattr(args, "layer_role", None):
        layer_roles = {}
        for spec in args.layer_role:
            if "=" not in spec:
                print(f"图层角色格式错误：{spec}（应为 文件名=角色）", file=sys.stderr)
                return 2
            filename, role = spec.split("=", 1)
            if not filename.strip() or not role.strip():
                print(f"图层角色格式错误：{spec}（应为 文件名=角色）", file=sys.stderr)
                return 2
            layer_roles[filename.strip()] = role.strip()

    try:
        report = run_check(args.path, bom_path=args.bom, cpl_path=args.cpl,
                           layer_roles=layer_roles, profile=args.profile)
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
