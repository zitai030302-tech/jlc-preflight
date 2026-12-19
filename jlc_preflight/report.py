"""Text and standalone HTML report rendering (Chinese UI)."""
from __future__ import annotations

import html
import json

from .checker import FAIL, INFO, PASS, WARN, Report

_ICONS = {PASS: "[通过]", WARN: "[警告]", FAIL: "[必改]", INFO: "[信息]"}
_LABELS = {PASS: "通过", WARN: "警告", FAIL: "必改", INFO: "信息"}
_COMPONENT_LABELS = {
    "qfn": "QFN", "qfp": "QFP", "soic": "SOIC", "sot": "SOT",
    "resistor": "电阻", "capacitor": "电容", "inductor": "电感",
    "electrolytic": "电解电容", "led": "LED", "crystal": "晶振",
    "usb": "USB", "header": "排针", "button": "按键", "sensor": "传感器",
    "generic": "其他",
}


def render_text(report: Report) -> str:
    lines = [
        f"嘉立创打板前检查 — {report.source}",
        f"评分 {report.score}/100 · {report.grade}",
    ]
    if report.layer_count:
        size = ""
        if report.board_size_mm:
            size = f" · 尺寸约 {report.board_size_mm[0]}×{report.board_size_mm[1]}mm"
        lines.append(f"层数 {report.layer_count}{size}")
    lines.append("")
    for level in (FAIL, WARN, PASS, INFO):
        items = [f for f in report.findings if f.level == level]
        if not items:
            continue
        lines.append(f"【{_LABELS[level]}】")
        for f in items:
            lines.append(f"{_ICONS[level]} [{f.category}] {f.title}")
            if f.detail:
                lines.append(f"    {f.detail}")
            if f.fix:
                lines.append(f"    怎么改：{f.fix}")
        lines.append("")
    if report.order_checklist:
        lines.append("【嘉立创下单参数清单】（照着下单页选）")
        for it in report.order_checklist:
            note = f"（{it['note']}）" if it.get("note") else ""
            lines.append(f"- {it['item']}：{it['value']}{note}")
        lines.append("")
    if report.stencil:
        card = report.stencil
        layers_s = ",".join(k for k, v in card.get("paste_layers", {}).items() if v) or "未检测到"
        lines.extend(["钢网信息卡：", f"    钢网层：{layers_s}",
                      f"    开口数量约：{card.get('aperture_count_approx', 0)} 个",
                      f"    建议钢框：{card.get('suggested_frame', '未知')}",
                      f"    {card.get('half_etch_note', '')}",
                      f"    {card.get('disclaimer', '')}", ""])
    if report.free_prototype:
        fp = report.free_prototype
        status = {True: "在尺寸/层数范围内", False: "超出尺寸/层数范围", None: "无法判断"}.get(
            fp.get("eligible"), "无法判断")
        lines.append(f"免费打样范围：{status}")
        lines.append(f"    {fp.get('hint', '')}")
        lines.append("    规则提醒：每月 2 张券、有效期 30 天，FR-4 1–6 层、长宽均 ≤100mm，免费券分 OSP 券与沉金券（沉金每月限免1次、沉金面积≤整板20%）；以官网最新规则为准。")
        lines.append(f"    官方说明：{fp.get('official_url', 'https://www.jlc.com/portal/server_guide_65083.html')}")
        lines.append("")
    if report.assembly:
        counts = report.assembly.get("counts", {})
        if counts:
            lines.append("贴片元件统计：" + "、".join(
                f"{_COMPONENT_LABELS.get(k, k)} {v}" for k, v in counts.items()))
            lines.append("")
    if report.orientation_suggestions:
        lines.append("CPL 方向修正建议（社区经验值，必须在嘉立创 SMT 预览逐个确认）")
        for item in report.orientation_suggestions:
            lines.append("    " + " · ".join(str(item.get(k, "")) for k in (
                "designator", "suggested_angle", "confidence", "reason")))
        lines.append("    原 CPL 不会自动修改；建议角度不是官方数据。")
        lines.append("")
    if report.drc:
        lines.append("【DFM 几何实测（advisory）】")
        for key, value in report.drc.get("metrics", {}).items():
            if isinstance(value, dict):
                status = value.get("status", "advisory")
                measured = value.get("measured_mm", value.get("value", "未知"))
                limit = value.get("limit_mm", "—")
                pos = value.get("position")
                where = f" @ {pos}" if pos else ""
                lines.append(f"    {key}：{measured} mm · 限值 {limit} mm · {status}{where}")
        if report.drc.get("sampled"):
            lines.append("    " + report.drc.get("sampling_disclosure", "几何结果已采样。"))
        lines.append("    阻焊桥 sliver 仅按阻焊开窗包络近似检查，区域膨胀与真实网络未建模；请以 EDA DRC 复核。")
        lines.append("")
        risks = report.assembly.get("orientation_risks", [])
        if risks:
            lines.append("贴片方向风险清单（请在嘉立创 SMT 预览逐项核对）")
            for item in risks:
                lines.append(f"    提醒 {item.get('designator', '')}：{item.get('reason', '')}")
            lines.append("    不自动修改旋转角度；极性/1脚方向需以封装和 SMT 预览为准。")
            lines.append("")
        suggestions = report.assembly.get("orientation_recommendations", [])
        if suggestions:
            lines.append("CPL 方向修正建议（社区经验值，必须在嘉立创 SMT 预览逐个确认）")
            for item in suggestions:
                lines.append(f"    {item.get('designator', '')}：建议角度 {item.get('suggested_angle')}°（偏移 {item.get('angle_offset')}°，置信度 {item.get('confidence')}）")
            lines.append("")
    if report.silkscreen_over_pad and report.silkscreen_over_pad.get("count"):
        n = report.silkscreen_over_pad["count"]
        lines.append(f"丝印压焊盘粗检：约 {n} 处（保守提示）")
        lines.append("    新手看这里：丝印油墨盖焊盘会影响焊接/贴片可靠性。移动丝印，或在 EDA 开启丝印避让焊盘后重导出。")
        lines.append("")
    if report.price_estimate:
        pe = report.price_estimate
        lines.append("费用估算（粗略区间）")
        for label, scenario in pe.get("scenarios", {}).items():
            rng = scenario.get("pcb_range_yuan", [])
            if len(rng) == 2:
                lines.append(f"    {label} PCB 约 ¥{rng[0]}–¥{rng[1]}（不含 SMT/特殊工艺）")
        if pe.get("disclaimer"):
            lines.append("    " + pe["disclaimer"])
        if pe.get("smt_note"):
            lines.append("    " + pe["smt_note"])
        if pe.get("tips"):
            lines.append("    省钱建议：" + "；".join(str(t) for t in pe["tips"]))
        lines.append("")
    if report.quote_facts:
        q = report.quote_facts
        size = q.get("size_mm")
        lines.append("报价事实（解析值，非厂商报价）")
        lines.append(f"    尺寸：{size[0]}×{size[1]} mm；面积：{q.get('area_cm2', '未识别')} cm²；层数：{q.get('layers', '未识别')}")
        lines.append(f"    孔数：{q.get('holes', 0)}；最小孔：{q.get('min_hole_mm', '未识别')} mm；SMT：{q.get('smd', 0)}；THT：{q.get('tht', 0)}")
        lines.append(f"    表面处理：{q.get('surface_finish', 'OSP')}；板厚：{q.get('thickness_mm', 1.6)} mm。以厂商下单页为准。")
        lines.append("")
    if report.bom and report.bom.missing_lcsc_links:
        lines.append("缺立创编号：搜索参考（仅打开链接，不会自动下单）")
        for item in report.bom.missing_lcsc_links[:12]:
            lines.append(f"    {item['label']}：{item['url']}")
        lines.append("")
    s = report.summary()
    lines.append("下单前必改：" + ("、".join(s["下单前必改"]) or "无"))
    lines.append("建议改：" + ("、".join(s["建议改"]) or "无"))
    lines.append("\n非嘉立创官方工具，最终以嘉立创工程审核为准。")
    return "\n".join(lines)


def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


def render_html(report: Report) -> str:
    if report.score >= 90:
        color = "#16a34a"
    elif report.score >= 75:
        color = "#ca8a04"
    elif report.score >= 60:
        color = "#ea580c"
    else:
        color = "#dc2626"
    rows = []
    for level in (FAIL, WARN, PASS, INFO):
        for f in report.findings:
            if f.level != level:
                continue
            detail = f"<p>{html.escape(f.detail)}</p>" if f.detail else ""
            if f.fix:
                detail += f'<p class="fix">怎么改：{html.escape(f.fix)}</p>'
            rows.append(
                f'<li class="{level}"><span class="tag">{_LABELS[level]}</span>'
                f"<div><b>[{html.escape(f.category)}] {html.escape(f.title)}</b>"
                f"{detail}</div></li>")
    meta = []
    if report.layer_count:
        meta.append(f"{report.layer_count} 层")
    if report.board_size_mm:
        meta.append(f"约 {report.board_size_mm[0]}×{report.board_size_mm[1]} mm")
    if report.drill:
        meta.append(f"{report.drill.hole_count} 个孔")
    style = (
        'body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;'
        "background:#f6f7f9;margin:0;padding:24px;color:#1f2937}"
        ".card{max-width:760px;margin:0 auto;background:#fff;border-radius:16px;"
        "padding:28px;box-shadow:0 4px 24px rgba(0,0,0,.08)}"
        f".score{{font-size:64px;font-weight:800;color:{color};line-height:1}}"
        ".grade{font-size:18px;font-weight:600;margin:6px 0}"
        ".meta{color:#6b7280;font-size:14px}"
        "ul{list-style:none;padding:0}"
        "li{display:flex;gap:10px;padding:10px 0;border-bottom:1px solid #eef0f3}"
        "li p{margin:4px 0 0;color:#6b7280;font-size:14px}"
        ".tag{flex:none;height:fit-content;padding:2px 8px;border-radius:999px;"
        "font-size:12px;font-weight:700}"
        ".fail .tag{background:#fee2e2;color:#b91c1c}"
        ".warn .tag{background:#fef3c7;color:#92400e}"
        ".pass .tag{background:#dcfce7;color:#166534}"
        ".info .tag{background:#e0e7ff;color:#3730a3}"
        ".foot{color:#9ca3af;font-size:12px;margin-top:18px}"
        "li p.fix{color:#2563eb}"
        ".checklist{margin-top:20px;background:#f8fafc;border-radius:12px;padding:16px 20px}"
        ".checklist h3{margin:0 0 10px;font-size:16px}"
        ".checklist table{border-collapse:collapse;width:100%;font-size:14px}"
        ".checklist td{padding:6px 8px;border-bottom:1px solid #e6eaf0;vertical-align:top}"
        ".checklist td:first-child{font-weight:700;white-space:nowrap}"
        ".checklist .note{color:#6b7280}"
        ".free{margin-top:20px;background:#ecfdf5;border:1px solid #bbf7d0;border-radius:12px;padding:12px 16px;font-size:14px}"
        ".free.bad{background:#fff7ed;border-color:#fed7aa}"
    )
    checklist_html = ""
    if report.order_checklist:
        rows_c = "".join(
            f"<tr><td>{html.escape(it['item'])}</td>"
            f"<td>{html.escape(it['value'])}"
            + (f' <span class="note">（{html.escape(it["note"])}）</span>'
               if it.get("note") else "")
            + "</td></tr>"
            for it in report.order_checklist)
        checklist_html = ('<div class="checklist"><h3>嘉立创下单参数清单'
                          f'</h3><table>{rows_c}</table></div>')
    free_html = ""
    if report.free_prototype:
        fp = report.free_prototype
        eligible = fp.get("eligible")
        cls = "free" + (" bad" if eligible is False else "")
        label = {True: "在尺寸/层数范围内", False: "超出尺寸/层数范围", None: "无法判断"}.get(eligible, "无法判断")
        free_html = (f'<div class="{cls}"><b>免费打样范围提醒：{label}</b>'
                     f'<div>{html.escape(fp.get("hint", ""))}</div>'
                     '<div>每月 2 张券、有效期 30 天，FR-4 1–6 层、长宽均 ≤100mm，免费券分 OSP 券与沉金券（沉金每月限免1次、沉金面积≤整板20%）。以嘉立创官网最新规则为准。 '
                     f'<a href="{html.escape(fp.get("official_url", "https://www.jlc.com/portal/server_guide_65083.html"))}">查看官方说明</a></div></div>')
    assembly_html = ""
    if report.assembly and report.assembly.get("counts"):
        bits = "、".join(f"{html.escape(_COMPONENT_LABELS.get(k, str(k)))} {v}"
                         for k, v in report.assembly["counts"].items())
        risk_html = ""
        risks = report.assembly.get("orientation_risks", [])
        if risks:
            risk_html = '<h4>贴片方向风险清单（在嘉立创 SMT 预览核对）</h4><ul>' + ''.join(
                f'<li>提醒 {html.escape(str(x.get("designator", "")))}：{html.escape(str(x.get("reason", "")))}</li>' for x in risks
            ) + '</ul><div class="note">不自动修改旋转角度，极性/1脚方向需以封装和 SMT 预览为准。</div>'
        assembly_html = f'<div class="checklist"><h3>贴片元件统计</h3><div>{bits}</div>{risk_html}</div>'
    direction_html = ""
    if report.orientation_suggestions:
        rows_d = "".join(
            f"<tr><td>{html.escape(str(x.get('designator','')))}</td>"
            f"<td>{html.escape(str(x.get('suggested_angle','')))}°</td>"
            f"<td>{html.escape(str(x.get('confidence','')))}</td>"
            f"<td>{html.escape(str(x.get('reason','')))}</td></tr>"
            for x in report.orientation_suggestions)
        direction_html = ('<div class="checklist"><h3>CPL 方向修正建议</h3>'
                          '<div class="note">社区经验值，必须在嘉立创 SMT 预览逐个确认，原 CPL 不修改。</div>'
                          '<table><tr><td>位号</td><td>建议角度</td><td>置信度</td><td>原因</td></tr>'
                          + rows_d + '</table></div>')
    drc_html = ""
    if report.drc:
        rows_m = []
        for key, value in report.drc.get("metrics", {}).items():
            if isinstance(value, dict):
                rows_m.append('<tr><td>' + html.escape(str(key)) + '</td><td>'
                              + html.escape(str(value.get("measured_mm", value.get("value", "未知"))))
                              + '</td><td>' + html.escape(str(value.get("limit_mm", "—")))
                              + '</td><td>' + html.escape(str(value.get("status", "advisory")))
                              + '</td><td>' + html.escape(str(value.get("position", "—"))) + '</td></tr>')
        drc_note = report.drc.get("sampling_disclosure", "采用 0.5mm 空间网格搜索并排除连通分量；区域填充未纳入统计。")
        drc_html = ('<div class="checklist"><h3>DFM 几何实测（advisory）</h3>'
                    '<div class="note">' + html.escape(str(drc_note)) + ' 阻焊桥 sliver 仅按开窗包络近似检查，请以 EDA DRC 复核。</div>'
                    '<table><tr><td>项目</td><td>实测 mm</td><td>JLC 参考 mm</td><td>结果</td><td>位置</td></tr>'
                    + ''.join(rows_m) + '</table></div>') if rows_m else ""
    silk_html = ""
    if report.silkscreen_over_pad and report.silkscreen_over_pad.get("count"):
        silk_html = (f'<div class="checklist"><h3>丝印压焊盘粗检：约 {report.silkscreen_over_pad["count"]} 处</h3>'
                     '<div>新手看这里：丝印油墨盖焊盘会影响焊接/贴片可靠性。移动丝印，或在 EDA 开启丝印避让焊盘后重导出。</div></div>')
    price_html = ""
    if report.price_estimate:
        pe = report.price_estimate
        rows_p = []
        for label, scenario in pe.get("scenarios", {}).items():
            rng = scenario.get("pcb_range_yuan", [])
            if len(rng) == 2:
                rows_p.append(f"<tr><td>{html.escape(label)}</td><td>¥{rng[0]}–¥{rng[1]}</td></tr>")
        if rows_p:
            price_html = ('<div class="checklist"><h3>费用估算（粗略区间）</h3><table>'
                          + ''.join(rows_p) + '</table>'
                          + f'<div class="note">{html.escape(pe.get("disclaimer", ""))}。{html.escape(pe.get("smt_note", ""))}</div></div>')
    quote_html = ""
    if report.quote_facts:
        q = report.quote_facts
        size = q.get("size_mm")
        size_text = f"{size[0]} × {size[1]} mm" if size else "未识别"
        quote_html = (f'<div class="checklist"><h3>报价事实卡</h3><table>'
                      f'<tr><td>尺寸/面积</td><td>{html.escape(size_text)} · {html.escape(str(q.get("area_cm2", "未识别")))} cm²</td></tr>'
                      f'<tr><td>层数/孔数</td><td>{html.escape(str(q.get("layers", "未识别")))} · {q.get("holes", 0)} 个 · 最小孔 {html.escape(str(q.get("min_hole_mm", "未识别")))} mm</td></tr>'
                      f'<tr><td>器件</td><td>SMT {q.get("smd", 0)} · THT {q.get("tht", 0)}</td></tr>'
                      f'<tr><td>选项</td><td>{html.escape(str(q.get("surface_finish", "OSP")))} · {html.escape(str(q.get("thickness_mm", 1.6)))} mm</td></tr>'
                      '</table><div class="note">仅为解析事实，不是厂商实时报价。</div></div>')
    stencil_html = ""
    if report.stencil:
        card = report.stencil
        layers_s = ",".join(k for k, v in card.get("paste_layers", {}).items() if v) or "未检测到"
        stencil_html = (f'<div class="checklist"><h3>钢网信息卡</h3><table>'
                        f'<tr><td>钢网层</td><td>{html.escape(layers_s)}</td></tr>'
                        f'<tr><td>开口数量</td><td>约 {card.get("aperture_count_approx", 0)} 个</td></tr>'
                        f'<tr><td>建议钢框</td><td>{html.escape(str(card.get("suggested_frame", "未知")))}</td></tr>'
                        f'</table><div class="note">{html.escape(card.get("half_etch_note", ""))} {html.escape(card.get("disclaimer", ""))}</div></div>')
    bom_html = ""
    if report.bom and report.bom.missing_lcsc_links:
        links = "".join(
            f'<li><a href="{html.escape(item["url"])}" target="_blank" rel="noreferrer">'
            f'{html.escape(item["label"])} · 搜索参考</a></li>'
            for item in report.bom.missing_lcsc_links[:12])
        bom_html = f'<div class="checklist"><h3>缺立创编号 · 搜索参考</h3><ul>{links}</ul></div>'
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>打板前检查报告 · {report.score} 分</title>\n"
        f"<style>{style}</style></head><body><div class=\"card\">\n"
        f'<div class="score">{report.score}'
        '<span style="font-size:24px;color:#9ca3af">/100</span></div>\n'
        f'<div class="grade">{html.escape(report.grade)}</div>\n'
        f'<div class="meta">{html.escape(report.source)} · '
        f"{' · '.join(meta)}</div>\n"
        f"<ul>{''.join(rows)}</ul>\n"
        f"{checklist_html}{stencil_html}{bom_html}{free_html}{assembly_html}{direction_html}{drc_html}{silk_html}{price_html}{quote_html}\n"
        '<div class="foot">jlc-preflight 本地生成 · 文件未上传任何服务器 · '
        "非嘉立创官方工具，最终以嘉立创工程审核为准。</div>\n"
        "</div></body></html>"
    )
