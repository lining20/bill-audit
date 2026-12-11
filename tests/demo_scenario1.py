"""S6 场景一端到端自动回放：按需求文档第八节 9 步走完整链路。

与人工演示的区别：本脚本全部通过真实 HTTP API 执行，每步带断言，
用于验收「至少一个场景端到端演示」（P0-28），也用于回归检查。

运行：PYTHONPATH=. .venv/bin/python tests/demo_scenario1.py
前提：后端服务已在 127.0.0.1:8000 运行。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

from demo_data import load_fixture, render_voucher_image, reset, scenario1_voucher_defs

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8000"
FIXTURE = load_fixture("scenario1.json")

_passed = 0
_failed = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global _passed, _failed
    if condition:
        _passed += 1
        print(f"  [OK] {label}" + (f" — {detail}" if detail else ""))
    else:
        _failed += 1
        print(f"  [FAIL] {label}" + (f" — {detail}" if detail else ""))


def step(n: int, title: str) -> None:
    print(f"\n步骤 {n}｜{title}")


def rename_doc_no(doc_id: str, doc_no: str) -> None:
    """演示脚本特权：把自动编号改成剧本约定编号，便于对照需求文档。"""
    from app.db.base import SessionLocal
    from app.db.models import Document

    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        doc.doc_no = doc_no
        db.commit()


def main() -> int:
    print("=" * 68)
    print("场景一：市场部大额技术服务费对公付款审核 — 端到端自动回放")
    print("=" * 68)

    # 前置：重置为 bare，场景一由本脚本从零创建
    state = reset("bare")
    print(f"\n前置重置：mode=bare，场景二对照单据 {state['scenario2']} 已就绪")

    data = FIXTURE["document"]
    voucher_defs = scenario1_voucher_defs(FIXTURE)

    with httpx.Client(base_url=BASE, timeout=90) as c:
        # ---------------------------------------------------------- 步骤 1
        step(1, "创建「对公付款单」，金额 500,000，收款方「某科技有限公司」")
        payload = {
            "doc_type": data["doc_type"], "applicant": data["applicant"],
            "department": data["department"], "payee": data["payee"],
            "amount": data["amount"], "currency": data["currency"],
            "subject": data["subject"], "extra": data["extra"], "items": [],
        }
        r = c.post("/documents", json=payload)
        check("创建单据返回 201", r.status_code == 201, r.text[:120] if r.status_code != 201 else "")
        if r.status_code != 201:
            return finish()
        doc = r.json()
        doc_id = doc["id"]
        rename_doc_no(doc_id, data["doc_no"])
        check("初始状态为草稿", doc["status"] == "draft")
        check("申报金额 500000", float(doc["amount"]) == 500000.0)
        print(f"     单据编号 {data['doc_no']} / id={doc_id}")

        # ---------------------------------------------------------- 步骤 2
        step(2, "录入明细：技术服务费 500,000")
        for item in FIXTURE["items"]:
            r = c.post(f"/documents/{doc_id}/items", json=item)
            check(f"添加明细「{item['name']}」", r.status_code == 200,
                  r.text[:120] if r.status_code != 200 else "")
        detail = c.get(f"/documents/{doc_id}").json()
        total = sum(float(i["amount"]) for i in detail["items"])
        check("明细合计 = 申报总额", total == 500000.0, f"合计 {total:,.2f}")

        # ---------------------------------------------------------- 步骤 3
        step(3, "上传增值税专票、采购合同、银行回单")
        voucher_ids: dict[str, str] = {}
        for vdef in voucher_defs:
            r = c.post(
                "/vouchers/upload",
                data={"document_id": doc_id, "page_count": vdef.get("page_count", 1)},
                files={"file": (vdef["file_name"], render_voucher_image(vdef),
                                vdef["mime_type"])},
            )
            check(f"上传 {vdef['file_name']}", r.status_code == 201,
                  r.text[:120] if r.status_code != 201 else "")
            if r.status_code == 201:
                voucher_ids[vdef["file_name"]] = r.json()["id"]
        vlist = c.get(f"/vouchers/document/{doc_id}").json()
        check("凭证共 3 份", vlist["total"] == 3, f"实际 {vlist['total']}")

        # ---------------------------------------------------------- 步骤 4
        step(4, "触发解析，抽取字段与坐标锚点")
        parsed_fields: dict[str, list[dict]] = {}
        for vdef in voucher_defs:
            vid = voucher_ids.get(vdef["file_name"])
            if not vid:
                continue
            r = c.post(f"/vouchers/{vid}/parse", params={"source": "fixture"})
            check(f"解析 {vdef['file_name']}",
                  r.status_code == 200 and r.json()["parse_status"] == "parsed",
                  r.text[:120] if r.status_code != 200 else f"{r.json()['field_count']} 个字段")
            if r.status_code == 200:
                parsed_fields[vdef["file_name"]] = r.json()["fields"]
        all_fields = [f for fs in parsed_fields.values() for f in fs]
        check("发票含税合计 = 500000",
              any(f["field_value"] == "500000.00" and f["field_name"] == "total_amount"
                  for f in all_fields))
        contract_fields = parsed_fields.get("技术服务合同.png", [])
        ratio = next((f for f in contract_fields if f["field_name"] == "payment_ratio"), None)
        check("合同抽出付款比例 40%", ratio is not None and ratio["field_value"] == "40%")
        check("合同锚点位于第 2 页且带 bbox",
              ratio is not None and ratio["page"] == 2 and ratio["bbox"] is not None,
              f"bbox={ratio['bbox'] if ratio else None}")
        check("全部字段均有置信度与归一化坐标",
              all(0 < f["confidence"] <= 1 for f in all_fields)
              and all(f["bbox"] and all(0 <= v <= 1 for v in f["bbox"])
                      for f in all_fields),
              f"{len(all_fields)} 个字段")

        # ---------------------------------------------------------- 步骤 5
        step(5, "提交单据")
        r = c.post(f"/documents/{doc_id}/actions",
                   json={"action": "submit", "actor": data["applicant"]})
        check("提交成功且状态 submitted",
              r.status_code == 200 and r.json()["status"] == "submitted",
              r.text[:120] if r.status_code != 200 else "")
        r = c.put(f"/documents/{doc_id}", json={"amount": 400000})
        check("提交后禁止编辑（状态机守卫）", r.status_code == 400,
              f"http={r.status_code}")

        # ---------------------------------------------------------- 步骤 6
        step(6, "自动核验与综合评级")
        r = c.post(f"/rules/evaluate/{doc_id}")
        check("规则评估接口正常", r.status_code == 200, r.text[:120] if r.status_code != 200 else "")
        evaluation = r.json()
        check("综合评级 = high", evaluation["risk_level"] == "high",
              f"实际 {evaluation['risk_level']}")
        rules = {x["rule_id"]: x for x in evaluation["results"]}
        check("命中 9 条规则中的核心项", len(evaluation["results"]) >= 4,
              f"共 {len(evaluation['results'])} 条")
        contract = rules.get("AMT_CONTRACT_PAYMENT")
        check("合同付款核验为严重",
              contract is not None and contract["level"] == "severe",
              contract["message"] if contract else "未命中")
        check("合同超额 300,000", contract is not None and "300,000.00" in contract["message"])
        check("合同风险带证据锚点",
              contract is not None and len(contract.get("evidence_refs") or []) >= 2,
              f"{len(contract['evidence_refs']) if contract else 0} 个锚点")
        supplier = rules.get("SUPPLIER_RISK")
        check("供应商风险为严重",
              supplier is not None and supplier["level"] == "severe",
              supplier["message"] if supplier else "未命中")

        # ---------------------------------------------------------- 步骤 7
        step(7, "财务初审员打开三栏审核工作台")
        r = c.post(f"/reviews/{doc_id}/start-review", params={"actor": "财务初审员-陈静"})
        check("进入复核中", r.status_code == 200 and r.json()["status"] == "reviewing")
        wb = c.get(f"/reviews/{doc_id}/workbench").json()
        check("工作台聚合单据/规则/凭证/复核/审计五类数据",
              all(k in wb for k in ("document", "rules", "vouchers", "reviews", "audit")))
        field_ids = {f["id"] for v in wb["vouchers"] for f in v["fields"]}
        anchored = [r_ for r_ in wb["rules"] if r_["evidence_refs"]]
        check("风险项证据锚点可反查到凭证字段",
              bool(anchored) and all(any(ref in field_ids for ref in r_["evidence_refs"])
                                    for r_ in anchored),
              f"{len(anchored)} 条风险项带锚点")
        target = next((r_ for r_ in wb["rules"]
                       if r_["rule_id"] == "AMT_CONTRACT_PAYMENT"), None)
        if target:
            r = c.post(f"/reviews/rule-results/{target['id']}/status",
                       json={"status": "confirmed", "actor": "财务初审员-陈静",
                             "comment": "合同第 2 页明确约定 40%，确认为异常"})
            check("风险项标记为「已确认」",
                  r.status_code == 200 and r.json()["status"] == "confirmed")

        # ---------------------------------------------------------- 步骤 8
        step(8, "录入批注并驳回")
        comment = FIXTURE["review_comment"]
        r = c.post(f"/reviews/{doc_id}/comments",
                   json={"action": "comment", "actor": "财务初审员-陈静",
                         "comment": comment})
        check("批注写入成功", r.status_code == 201)
        r = c.post(f"/reviews/{doc_id}/decision",
                   json={"action": "reject", "actor": "财务主管-赵敏", "comment": comment})
        check("驳回成功且状态 rejected",
              r.status_code == 200 and r.json()["status"] == "rejected",
              r.text[:150] if r.status_code != 200 else "")
        decision = r.json() if r.status_code == 200 else {}
        fp = decision.get("snapshot_fingerprint") or ""
        check("生成 64 位归档快照指纹", len(fp) == 64)
        r = c.post(f"/reviews/{doc_id}/decision",
                   json={"action": "approve", "actor": "财务主管-赵敏"})
        check("驳回后禁止再次审批（状态机守卫）", r.status_code == 400)
        audit = c.get(f"/reviews/{doc_id}/audit").json()
        actions = [a["action"] for a in audit]
        check("审计轨迹覆盖建单/上传/解析/提交/评估/标记/批注/驳回",
              all(any(k in a for a in actions)
                  for k in ("document.create", "voucher.upload", "voucher.parse",
                            "document.submit", "rules.evaluate", "review.rule_status",
                            "review.comment", "review.reject")),
              f"{len(audit)} 条审计记录：{', '.join(sorted(set(actions))[:6])} ...")

        # ---------------------------------------------------------- 步骤 9
        step(9, "导出 PDF / Excel 审查报告")
        r = c.post(f"/reports/generate/{doc_id}", params={"actor": "财务主管-赵敏"})
        check("报告归档生成", r.status_code == 200 and r.json()["report_no"].startswith("RPT-"),
              r.text[:120] if r.status_code != 200 else r.json()["report_no"])
        archive = r.json() if r.status_code == 200 else {}
        aid = archive.get("id")
        if aid:
            prev = c.get(f"/reports/{aid}/preview")
            check("在线预览包含五部分",
                  all(k in prev.text for k in (
                      "单据全景摘要", "综合风险结论", "金额多方交叉核对表",
                      "风险明细与证据链清单", "人工复核与审批轨迹")))
            check("预览含合同页码与定位文本", "40%" in prev.text and "第 2 页" in prev.text)
            pdf = c.get(f"/reports/{aid}/pdf")
            check("PDF 下载成功且非空",
                  pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and len(pdf.content) > 1000,
                  f"{len(pdf.content)} bytes")
            xlsx = c.get(f"/reports/{aid}/excel")
            check("Excel 下载成功且非空",
                  xlsx.status_code == 200 and xlsx.content[:2] == b"PK" and len(xlsx.content) > 1000,
                  f"{len(xlsx.content)} bytes")
            r2 = c.post(f"/reports/generate/{doc_id}")
            check("重复生成返回同一归档（不可变）", r2.json()["id"] == aid)

        finish_state = c.get(f"/documents/{doc_id}").json()
        check("终态：已驳回 / 高风险",
              finish_state["status"] == "rejected" and finish_state["risk_level"] == "high")

    return finish()


def finish() -> int:
    print("\n" + "=" * 68)
    print(f"回放结果：{_passed} 项通过，{_failed} 项失败")
    print("=" * 68)
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
