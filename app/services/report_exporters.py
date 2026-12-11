"""报告导出：PDF（reportlab）/ Excel（openpyxl）/ HTML（Jinja2），共用同一份报告数据。"""
from pathlib import Path

from jinja2 import Environment, BaseLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from app.config import BASE_DIR

EXPORT_DIR = BASE_DIR / "reports"
FONT_PATH = Path("/System/Library/Fonts/STHeiti Medium.ttc")
FONT_NAME = "CN"

_LEVEL_COLORS = {
    "severe": "#C0392B", "moderate": "#D68910", "info": "#2471A3",
    "high": "#C0392B", "medium": "#D68910", "low": "#2471A3", "none": "#1E8449",
}


def _register_font() -> None:
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames() and FONT_PATH.exists():
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH), subfontIndex=0))


def _money(value) -> str:
    if value is None:
        return "-"
    try:
        return f"¥{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def _fmt_dt(value) -> str:
    return (value or "-").replace("T", " ")[:19]


def export_pdf(report: dict) -> Path:
    """生成 PDF 审查报告，五部分齐全，含证据链页码与定位文本。"""
    _register_font()
    EXPORT_DIR.mkdir(exist_ok=True)
    path = EXPORT_DIR / f"{report['report_no']}.pdf"

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "CNBody", parent=styles["BodyText"], fontName=FONT_NAME,
        fontSize=9, leading=13, alignment=TA_LEFT,
    )
    small = ParagraphStyle(
        "CNSmall", parent=body, fontSize=8, leading=11,
        textColor=colors.HexColor("#555555"),
    )
    heading = ParagraphStyle(
        "CNHeading", parent=styles["Heading2"], fontName=FONT_NAME,
        fontSize=12, leading=16, spaceBefore=10, spaceAfter=6,
        textColor=colors.HexColor("#1F2D3D"),
    )
    title = ParagraphStyle(
        "CNTitle", parent=styles["Title"], fontName=FONT_NAME,
        fontSize=18, leading=24, spaceAfter=4,
    )
    note = ParagraphStyle("CNNote", parent=small, fontSize=7.5, leading=10)

    def p(text, style=body) -> Paragraph:
        return Paragraph(str(text or "").replace("&", "&amp;").replace("<", "&lt;"), style)

    def make_table(data: list[list], widths: list[float], header: bool = True) -> Table:
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [
            ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#DCDFE6")),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#F7F9FB")]),
        ]
        if header:
            style += [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2D3D")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ]
        t.setStyle(TableStyle(style))
        return t

    story = []
    s = report["summary"]
    c = report["conclusion"]

    story.append(p("财务单据智能风险审查报告", title))
    story.append(p(f"报告编号：{report['report_no']}　|　生成时间：{_fmt_dt(report['generated_at'])}"
                   f"　|　规则版本：{report['rule_version']}", small))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#1F2D3D")))
    story.append(Spacer(1, 6))

    # 1. 单据全景摘要
    story.append(p("一、单据全景摘要", heading))
    story.append(make_table([
        ["项目", "内容", "项目", "内容"],
        ["单据编号", s["doc_no"], "单据类型", s["doc_type"]],
        ["申请人", s["applicant"], "所属部门", s["department"]],
        ["收款单位", s["payee"], "申报金额", _money(s["amount"]) + " " + s["currency"]],
        ["申请事由", s["subject"] or "-", "提交时间", _fmt_dt(s["submitted_at"])],
    ], [28 * mm, 58 * mm, 28 * mm, 58 * mm]))

    # 2. 综合风险结论
    story.append(p("二、综合风险结论", heading))
    story.append(make_table([
        ["整体风险等级", "严重风险项", "中度风险项", "提示项"],
        [c["risk_label"], str(c["severe_count"]), str(c["moderate_count"]),
         str(c["info_count"])],
    ], [42 * mm, 42 * mm, 42 * mm, 42 * mm]))
    story.append(Spacer(1, 4))
    story.append(p(f"系统推荐处置建议：{c['disposal']}", body))
    if report.get("fingerprint"):
        story.append(p(f"单据快照指纹：{report['fingerprint']}", note))

    # 3. 金额多方交叉核对表
    story.append(p("三、金额多方交叉核对表", heading))
    rows = [["核对项", "金额", "说明"]]
    for item in report["cross_check"]:
        rows.append([item["item"], _money(item["value"]), item["note"] or "-"])
    story.append(make_table(rows, [42 * mm, 38 * mm, 88 * mm]))

    # 4. 风险明细与证据链清单
    story.append(p("四、风险明细与证据链清单", heading))
    rows = [["规则编号", "级别", "异常指标", "判断依据", "定位证据"]]
    for r in report["risk_details"]:
        actual = r["actual"] or "-"
        threshold = r["threshold"] or "-"
        metric = f"实测 {actual}\n基准 {threshold}"
        ev_lines = []
        for e in r["evidence"]:
            line = f"{e['file_name']} 第{e['page']}页"
            if e.get("raw_text"):
                line += f"\n定位文本：{e['raw_text']}"
            ev_lines.append(line)
        rows.append([
            r["rule_id"],
            r["level_label"],
            metric,
            r["message"],
            "\n".join(ev_lines) if ev_lines else "无凭证锚点",
        ])
    story.append(make_table(rows, [30 * mm, 14 * mm, 36 * mm, 44 * mm, 44 * mm]))

    # 5. 人工复核与审批轨迹
    story.append(PageBreak())
    story.append(p("五、人工复核与审批轨迹", heading))
    rows = [["复核人员", "处理动作", "审批意见", "时间戳"]]
    for r in report["review_trace"]:
        rows.append([r["reviewer"], r["action_label"], r["comment"] or "-",
                     _fmt_dt(r["created_at"])])
    if len(rows) == 1:
        rows.append(["-", "暂无复核记录", "-", "-"])
    story.append(make_table(rows, [26 * mm, 30 * mm, 74 * mm, 38 * mm]))
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#DCDFE6")))
    story.append(p("本报告由财务单据智能风险审核系统自动生成，证据链锚点对应凭证原件坐标位置。", note))

    SimpleDocTemplate(
        str(path), pagesize=A4,
        leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
        title=report["report_no"],
    ).build(story)
    return path


def export_excel(report: dict) -> Path:
    """生成 Excel 审查报告，四个 sheet 覆盖五部分内容。"""
    EXPORT_DIR.mkdir(exist_ok=True)
    path = EXPORT_DIR / f"{report['report_no']}.xlsx"
    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="1F2D3D")
    header_font = Font(color="FFFFFF", bold=True)
    wrap = Alignment(wrap_text=True, vertical="top")

    def setup(ws, headers: list[str], widths: list[int]) -> None:
        ws.append(headers)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = wrap
        ws.freeze_panes = "A2"

    def finish(ws) -> None:
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = wrap

    s, c = report["summary"], report["conclusion"]

    ws = wb.active
    ws.title = "单据摘要"
    setup(ws, ["项目", "内容", "项目", "内容"], [16, 34, 16, 34])
    ws.append(["报告编号", report["report_no"], "生成时间", _fmt_dt(report["generated_at"])])
    ws.append(["单据编号", s["doc_no"], "单据类型", s["doc_type"]])
    ws.append(["申请人", s["applicant"], "所属部门", s["department"]])
    ws.append(["收款单位", s["payee"], "申报金额", _money(s["amount"]) + " " + s["currency"]])
    ws.append(["申请事由", s["subject"] or "-", "提交时间", _fmt_dt(s["submitted_at"])])
    ws.append(["整体风险等级", c["risk_label"], "严重/中度/提示",
               f"{c['severe_count']} / {c['moderate_count']} / {c['info_count']}"])
    ws.append(["推荐处置建议", c["disposal"], "规则版本", report["rule_version"]])
    ws.append(["单据快照指纹", report.get("fingerprint") or "-", "", ""])
    finish(ws)

    ws = wb.create_sheet("金额交叉核对")
    setup(ws, ["核对项", "金额", "说明"], [24, 20, 60])
    for item in report["cross_check"]:
        ws.append([item["item"], float(item["value"]) if item["value"] is not None else None,
                   item["note"] or "-"])
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        for cell in row:
            cell.number_format = '#,##0.00'
    finish(ws)

    ws = wb.create_sheet("风险与证据链")
    setup(ws, ["规则编号", "级别", "异常指标", "判断依据", "处置建议",
               "复核状态", "证据凭证", "页码", "定位文本"],
          [24, 8, 30, 42, 42, 10, 24, 8, 46])
    for r in report["risk_details"]:
        if not r["evidence"]:
            ws.append([r["rule_id"], r["level_label"],
                       f"实测 {r['actual'] or '-'} / 基准 {r['threshold'] or '-'}",
                       r["message"], r["suggestion"] or "-", r["status"],
                       "无凭证锚点", "-", "-"])
        else:
            for e in r["evidence"]:
                ws.append([r["rule_id"], r["level_label"],
                           f"实测 {r['actual'] or '-'} / 基准 {r['threshold'] or '-'}",
                           r["message"], r["suggestion"] or "-", r["status"],
                           e["file_name"], e["page"], e.get("raw_text") or "-"])
    finish(ws)

    ws = wb.create_sheet("复核审批轨迹")
    setup(ws, ["复核人员", "处理动作", "审批意见", "时间戳"], [18, 18, 70, 24])
    for r in report["review_trace"]:
        ws.append([r["reviewer"], r["action_label"], r["comment"] or "-",
                   _fmt_dt(r["created_at"])])
    if not report["review_trace"]:
        ws.append(["-", "暂无复核记录", "-", "-"])
    finish(ws)

    wb.save(str(path))
    return path


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{{ report.report_no }} 风险审查报告</title>
<style>
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
     color:#1f2d3d;max-width:960px;margin:0 auto;padding:28px;font-size:13px;line-height:1.6}
h1{font-size:22px;margin:0 0 6px}h2{font-size:15px;margin:22px 0 8px;padding-left:8px;
  border-left:3px solid #409eff}
.meta{color:#909399;font-size:12px;border-bottom:1px solid #e4e7ed;padding-bottom:10px}
table{width:100%;border-collapse:collapse;margin-bottom:8px;font-size:12px}
th{background:#1f2d3d;color:#fff;text-align:left;padding:6px 8px}
td{border:1px solid #e4e7ed;padding:6px 8px;vertical-align:top}
tr:nth-child(even) td{background:#f9fbfd}
.severe{color:#c0392b;font-weight:600}.moderate{color:#d68910;font-weight:600}
.info{color:#2471a3}.high{color:#c0392b;font-weight:600}.none{color:#1e8449}
.evidence{font-size:11px;color:#606266}
.footer{margin-top:26px;border-top:1px solid #e4e7ed;padding-top:10px;
  color:#909399;font-size:11px}
</style></head><body>
<h1>财务单据智能风险审查报告</h1>
<div class="meta">报告编号 {{ report.report_no }} ｜ 生成时间 {{ report.generated_at|replace('T',' ')|truncate(19,true) }}
  ｜ 规则版本 {{ report.rule_version }}</div>
<h2>一、单据全景摘要</h2>
<table><tr><th>项目</th><th>内容</th><th>项目</th><th>内容</th></tr>
<tr><td>单据编号</td><td>{{ s.doc_no }}</td><td>单据类型</td><td>{{ s.doc_type }}</td></tr>
<tr><td>申请人</td><td>{{ s.applicant }}</td><td>所属部门</td><td>{{ s.department }}</td></tr>
<tr><td>收款单位</td><td>{{ s.payee }}</td><td>申报金额</td><td>{{ money(s.amount) }} {{ s.currency }}</td></tr>
<tr><td>申请事由</td><td>{{ s.subject or '-' }}</td><td>提交时间</td><td>{{ fmt_dt(s.submitted_at) }}</td></tr>
</table>
<h2>二、综合风险结论</h2>
<table><tr><th>整体风险等级</th><th>严重风险项</th><th>中度风险项</th><th>提示项</th></tr>
<tr><td class="{{ c.risk_level }}">{{ c.risk_label }}</td><td>{{ c.severe_count }}</td>
<td>{{ c.moderate_count }}</td><td>{{ c.info_count }}</td></tr></table>
<p><b>系统推荐处置建议：</b>{{ c.disposal }}</p>
{% if report.fingerprint %}<p class="evidence">单据快照指纹：{{ report.fingerprint }}</p>{% endif %}
<h2>三、金额多方交叉核对表</h2>
<table><tr><th>核对项</th><th>金额</th><th>说明</th></tr>
{% for item in report.cross_check %}<tr><td>{{ item.item }}</td><td>{{ money(item.value) }}</td>
<td>{{ item.note or '-' }}</td></tr>{% endfor %}</table>
<h2>四、风险明细与证据链清单</h2>
<table><tr><th>规则编号</th><th>级别</th><th>异常指标</th><th>判断依据</th><th>定位证据</th></tr>
{% for r in report.risk_details %}<tr><td>{{ r.rule_id }}</td>
<td class="{{ r.level }}">{{ r.level_label }}</td>
<td>实测 {{ r.actual or '-' }}<br>基准 {{ r.threshold or '-' }}</td>
<td>{{ r.message }}</td><td class="evidence">
{% for e in r.evidence %}{{ e.file_name }} 第{{ e.page }}页<br>
定位文本：{{ e.raw_text or '-' }}<br>{% else %}无凭证锚点{% endfor %}</td></tr>
{% endfor %}</table>
<h2>五、人工复核与审批轨迹</h2>
<table><tr><th>复核人员</th><th>处理动作</th><th>审批意见</th><th>时间戳</th></tr>
{% for r in report.review_trace %}<tr><td>{{ r.reviewer }}</td><td>{{ r.action_label }}</td>
<td>{{ r.comment or '-' }}</td><td>{{ fmt_dt(r.created_at) }}</td></tr>
{% else %}<tr><td colspan="4">暂无复核记录</td></tr>{% endfor %}</table>
<div class="footer">本报告由财务单据智能风险审核系统自动生成，证据链锚点对应凭证原件坐标位置。</div>
</body></html>"""


def render_html(report: dict) -> str:
    """在线预览用富文本报告，与 PDF/Excel 同源。"""
    env = Environment(
        loader=BaseLoader(),
        autoescape=select_autoescape(["html"]),
    )
    env.filters["money"] = _money
    env.filters["fmt_dt"] = _fmt_dt
    return env.from_string(_HTML_TEMPLATE).render(
        report=report, s=report["summary"], c=report["conclusion"],
        money=_money, fmt_dt=_fmt_dt,
    )
