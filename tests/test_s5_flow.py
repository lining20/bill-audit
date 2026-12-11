"""S5 报告与审计端到端验证：五部分内容、三种格式一致、归档指纹、审计轨迹。"""
import httpx
from openpyxl import load_workbook
from pypdf import PdfReader

BASE = "http://127.0.0.1:8000"
PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {detail}")


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=60) as c:
        # 场景一：高风险待审，已有规则结果和证据锚点
        doc_id = c.get("/documents", params={"doc_no": "BK-2026-0012"}).json()["items"][0]["id"]

        # 1. 生成报告（幂等）
        r = c.post(f"/reports/generate/{doc_id}")
        check("生成报告", r.status_code == 200, r.text[:200])
        archive = r.json()
        aid = archive["id"]
        check("报告编号格式", archive["report_no"].startswith("RPT-"), archive["report_no"])
        check("归档指纹 64 位", len(archive["fingerprint"]) == 64)
        check("PDF/Excel 均已落盘", archive["has_pdf"] and archive["has_excel"])

        r2 = c.post(f"/reports/generate/{doc_id}")
        check("重复生成幂等", r2.json()["id"] == aid)

        # 2. 列表与检索
        r = c.get("/reports", params={"doc_id": doc_id})
        check("报告列表按单据筛选", any(x["id"] == aid for x in r.json()))

        # 3. PDF：五部分齐全 + 中文 + 证据链
        r = c.get(f"/reports/{aid}/pdf")
        check("PDF 下载", r.status_code == 200 and r.content[:4] == b"%PDF")
        open("/tmp/s5_report.pdf", "wb").write(r.content)
        reader = PdfReader("/tmp/s5_report.pdf")
        pdf_text = "\n".join(p.extract_text() for p in reader.pages)
        for section in ["单据全景摘要", "综合风险结论", "金额多方交叉核对表",
                        "风险明细与证据链清单", "人工复核与审批轨迹"]:
            check(f"PDF 含「{section}」", section in pdf_text)
        for kw in ["500,000.00", "200,000.00", "40%", "定位文本", "AMT_CONTRACT_PAYMENT"]:
            check(f"PDF 含关键数据 {kw}", kw in pdf_text)
        check("PDF 中文无乱码", "财务单据智能风险审查报告" in pdf_text)

        # 4. Excel：四 sheet + 关键数据
        r = c.get(f"/reports/{aid}/excel")
        check("Excel 下载", r.status_code == 200 and r.content[:2] == b"PK")
        open("/tmp/s5_report.xlsx", "wb").write(r.content)
        wb = load_workbook("/tmp/s5_report.xlsx")
        check("Excel sheet 结构", set(wb.sheetnames) == {
            "单据摘要", "金额交叉核对", "风险与证据链", "复核审批轨迹"})
        sheet_text = "\n".join(
            str(cell.value) for ws in wb.worksheets for row in ws.iter_rows() for cell in row
            if cell.value is not None
        )
        for kw in ["BK-2026-0012", "高风险", "500,000.00", "AMT_CONTRACT_PAYMENT", "定位文本"]:
            check(f"Excel 含关键数据 {kw}", kw in sheet_text)
        import re
        pdf_rules = set(re.findall(r"(?:AMT|STD|DUP|ANOMALY|SUPPLIER)_[A-Z_]+", pdf_text))
        excel_rules = {row[0].value for row in wb["风险与证据链"].iter_rows(min_row=2)
                       if row[0].value}
        check("PDF/Excel 风险规则集合一致", pdf_rules == excel_rules,
              f"pdf={pdf_rules} excel={excel_rules}")

        # 5. HTML 预览：与 PDF/Excel 同源
        r = c.get(f"/reports/{aid}/preview")
        check("在线预览", r.status_code == 200 and "text/html" in r.headers.get("content-type", ""))
        html = r.text
        for section in ["单据全景摘要", "综合风险结论", "金额多方交叉核对表",
                        "风险明细与证据链清单", "人工复核与审批轨迹"]:
            check(f"预览含「{section}」", section in html)
        check("预览含归档编号", archive["report_no"] in html)
        check("预览含归档指纹", archive["fingerprint"][:20] in html)

        # 6. 审计轨迹：操作人/动作/时间/规则版本/快照指纹
        r = c.get(f"/reports/audit/{doc_id}")
        check("审计轨迹查询", r.status_code == 200)
        audit = r.json()
        check("审计含报告生成动作", any(a["action"] == "report.generate" for a in audit))
        check("审计含规则评估动作", any(a["action"] == "rules.evaluate" for a in audit))
        gen = next((a for a in audit if a["action"] == "report.generate"), {})
        check("报告审计含规则版本", bool(gen.get("rule_version")))
        check("报告审计含操作人", bool(gen.get("actor")))
        check("报告审计含时间戳", bool(gen.get("created_at")))
        check("报告审计含快照指纹", bool(gen.get("snapshot_fingerprint") or gen["detail"].get("fingerprint")))

        # 7. 报告详情接口
        r = c.get(f"/reports/{aid}")
        check("报告详情", r.status_code == 200 and r.json()["report_no"] == archive["report_no"])

    print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
