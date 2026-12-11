"""S7 场景二端到端自动回放：差旅超标 + 重复发票 → 退回补充材料。

与场景一的区别：
- 展示 P0-16 费用标准超额、P0-17 重复发票查重两条核心规则；
- 额外验证 S7 增强项：规则阈值配置动态生效、批量导入、快照 diff、风控大盘。

运行：PYTHONPATH=. .venv/bin/python tests/demo_scenario2.py
前提：后端服务已在 127.0.0.1:8000 运行。
"""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

from demo_data import load_fixture, reset

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8000"
FIXTURE = load_fixture("scenario2.json")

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


def finish() -> int:
    print("\n" + "=" * 68)
    print(f"回放结果：{_passed} 项通过，{_failed} 项失败")
    print("=" * 68)
    return 0 if _failed == 0 else 1


def main() -> int:
    print("=" * 68)
    print("场景二：差旅报销超标 + 重复发票 — 端到端自动回放（含 S7 增强项）")
    print("=" * 68)

    state = reset("bare")
    print(f"\n前置重置：mode=bare，场景二单据 {state['scenario2']} 已按剧本装配（已提交并评估）")
    doc_no = FIXTURE["document"]["doc_no"]

    with httpx.Client(base_url=BASE, timeout=90) as c:
        # ---------------------------------------------------------- 步骤 1
        step(1, "定位场景二单据，核对申报金额与明细")
        listing = c.get("/documents", params={"doc_no": doc_no}).json()
        check("台账可检索到场景二单据",
              listing["total"] == 1, f"total={listing['total']}")
        if listing["total"] != 1:
            return finish()
        doc = listing["items"][0]
        doc_id = doc["id"]
        check("申报金额 6,800 元", float(doc["amount"]) == 6800.0,
              f"{float(doc['amount']):,.2f}")
        check("状态为已提交", doc["status"] == "submitted", doc["status"])
        check("综合评级 high", doc["risk_level"] == "high", doc["risk_level"])

        detail = c.get(f"/documents/{doc_id}").json()
        items_total = sum(float(i["amount"]) for i in detail["items"])
        check("三条明细合计 = 6,800", items_total == 6800.0, f"{items_total:,.2f}")
        check("明细含超标住宿费 5,400",
              any(i["name"] == "酒店住宿费" and float(i["amount"]) == 5400.0
                  for i in detail["items"]))

        # ---------------------------------------------------------- 步骤 2
        step(2, "核对三张凭证与字段锚点")
        vlist = c.get(f"/vouchers/document/{doc_id}").json()
        check("凭证共 3 份（高铁票/酒店水单/餐饮发票）",
              vlist["total"] == 3, f"实际 {vlist['total']}")
        all_fields = [f for v in vlist["items"] for f in v.get("fields", [])]
        check("凭证字段均带归一化 bbox 与置信度",
              bool(all_fields) and all(
                  f.get("bbox") and all(0 <= x <= 1 for x in f["bbox"])
                  and 0 < f.get("confidence", 0) <= 1 for f in all_fields),
              f"{len(all_fields)} 个字段")
        meal = next((f for f in all_fields if f["field_name"] == "invoice_no"), None)
        check("餐饮发票抽出重复发票号 00881234",
              meal is not None and meal["field_value"] == "00881234",
              meal["field_value"] if meal else "未命中")

        # ---------------------------------------------------------- 步骤 3
        step(3, "自动核验：标准超额 + 重复发票")
        r = c.post(f"/rules/evaluate/{doc_id}")
        check("规则评估接口正常", r.status_code == 200,
              r.text[:120] if r.status_code != 200 else "")
        evaluation = r.json() if r.status_code == 200 else {}
        rules = {x["rule_id"]: x for x in evaluation.get("results", [])}
        expected = {x["rule_id"]: x["level"] for x in FIXTURE["expected_rule_results"]}
        check("命中的规则集合与剧本预期一致",
              set(rules) == set(expected),
              f"命中 {sorted(rules)}，预期 {sorted(expected)}")
        for rid, level in expected.items():
            actual = rules.get(rid, {}).get("level")
            check(f"{rid} 级别 = {level}", actual == level, f"实际 {actual}")
        check("综合评级 high", evaluation.get("risk_level") == "high",
              str(evaluation.get("risk_level")))
        std = rules.get("STD_TRAVEL_LIMIT")
        check("标准超额提示含 35%", std is not None and "35%" in std["message"],
              std["message"] if std else "未命中")
        dup = rules.get("DUP_INVOICE")
        prior_no = FIXTURE["prior_document"]["doc_no"]
        prior = c.get("/documents", params={"doc_no": prior_no}).json()
        prior_ok = prior["total"] == 1 and prior["items"][0]["status"] == "approved"
        prior_vouchers = (c.get(f"/vouchers/document/{prior['items'][0]['id']}").json()
                          if prior_ok else {"items": []})
        prior_has_same_invoice = any(
            f["field_name"] == "invoice_no" and f["field_value"] == "00881234"
            for v in prior_vouchers["items"] for f in v.get("fields", [])
        )
        check("重复发票真实来源于已归档单据 BX-2026-0298",
              prior_ok and prior_has_same_invoice and dup is not None,
              dup["message"] if dup else "未命中")

        # ---------------------------------------------------------- 步骤 4
        step(4, "S7：修改规则阈值配置并验证规则引擎动态读取新值")
        before = c.get("/config/rules").json()
        tol_before = next((x for x in before if x["config_key"] == "market_price_tolerance"), None)
        check("配置页可读到市场价容差", tol_before is not None,
              str(tol_before["config_value"]) if tol_before else "-")

        # 查重窗口改小到 1 天：本单发票 2026-11-18 与历史单同日，
        # 窗口 = 1 时差 0 天仍在窗口内；改为 0 表示「不限制」，
        # 这里用「阈值回显进规则消息」来证明引擎确实读到了新值。
        r = c.put("/config/rules/invoice_dup_window_days",
                  json={"config_value": "30", "actor": "财务主管-赵敏"})
        check("查重窗口改为 30 天", r.status_code == 200
              and str(r.json().get("raw_value")) == "30",
              str(r.json().get("raw_value")))
        r2 = c.post(f"/rules/evaluate/{doc_id}").json()
        dup2 = next((x for x in r2["results"] if x["rule_id"] == "DUP_INVOICE"), None)
        check("规则引擎读到新阈值：消息回显「查重窗口 30 天」",
              dup2 is not None and "查重窗口 30 天" in dup2["message"],
              dup2["message"] if dup2 else "未命中")

        r = c.put("/config/rules/market_price_tolerance", json={"config_value": "bad"})
        check("非法配置值被拦截", r.status_code == 400, f"http={r.status_code}")
        audit_cfg = c.get("/config/audit").json()
        check("配置变更写入审计轨迹",
              any(a["action"] == "config.update"
                  and a["detail"].get("to") == "30" for a in audit_cfg),
              f"{len(audit_cfg)} 条配置审计")

        # 还原为 90 天，并再次确认规则读到还原值
        c.put("/config/rules/invoice_dup_window_days", json={"config_value": "90"})
        r3 = c.post(f"/rules/evaluate/{doc_id}").json()
        dup3 = next((x for x in r3["results"] if x["rule_id"] == "DUP_INVOICE"), None)
        check("还原 90 天后规则结果同步恢复",
              dup3 is not None and "查重窗口 90 天" in dup3["message"],
              dup3["message"] if dup3 else "未命中")

        # ---------------------------------------------------------- 步骤 5
        step(5, "S7：批量导入与快照 diff")
        csv_text = (
            "doc_type,applicant,department,payee,amount,currency,subject,item_name,item_amount\n"
            "expense,批量A,销售部,某酒店,800,CNY,S7批量导入A,住宿费,800\n"
            "expense,批量B,市场部,某供应商,1200,CNY,S7批量导入B,物料费,1200\n"
            "expense,批量C,技术部,某某,not-a-number,CNY,脏数据行,,\n"
        )
        r = c.post("/documents/batch-import", json={"csv": csv_text})
        imp = r.json()
        check("批量导入逐行处理，成功 2 失败 1",
              imp["total"] == 3 and imp["created"] == 2 and imp["failed"] == 1,
              f"{imp['created']}/{imp['failed']}")
        check("脏数据行返回具体错误", bool(imp["errors"])
              and imp["errors"][0]["row"] == 3,
              imp["errors"][0]["error"] if imp["errors"] else "-")
        imported_id = imp["created_docs"][0]["id"]

        snaps = c.get(f"/documents/{imported_id}/snapshots").json()
        check("建单自动留一版快照", len(snaps) == 1 and snaps[0]["action"] == "create",
              f"{len(snaps)} 版")
        r = c.put(f"/documents/{imported_id}", json={"amount": 900, "subject": "S7批量导入A（修改）"})
        check("草稿可编辑", r.status_code == 200, f"http={r.status_code}")
        diff = c.get(f"/documents/{imported_id}/diff",
                     params={"from_version": 1, "to_version": 2}).json()
        changed = [x["label"] for x in diff["changes"]]
        check("快照 diff 识别金额与事由变更",
              any("金额" in x for x in changed) and any("事由" in x for x in changed),
              ", ".join(changed))
        check("两版指纹不同", diff["same_fingerprint"] is False)

        # ---------------------------------------------------------- 步骤 6
        step(6, "S7：风控总览大盘")
        dash = c.get("/dashboard/summary").json()
        check("大盘指标卡齐全",
              all(k in dash["metrics"] for k in
                  ("pending_count", "high_risk_count", "total_amount",
                   "intercepted_amount", "document_count", "rule_hit_count")),
              str(dash["metrics"]))
        dist = {x["key"]: x["count"] for x in dash["risk_distribution"]}
        check("风险分布含五档（新增未核对）",
              len(dash["risk_distribution"]) == 5 and "unverified" in dist,
              str(dist))
        check("含风险排行与金额分布",
              bool(dash["risk_ranking"]) and len(dash["amount_distribution"]) == 5)
        check("含待办任务与最近动态",
              bool(dash["todos"]) and bool(dash["activity"]),
              f"待办 {len(dash['todos'])} / 动态 {len(dash['activity'])}")

        # ---------------------------------------------------------- 步骤 7
        step(7, "财务初审员在工作台复核并标记风险项")
        r = c.post(f"/reviews/{doc_id}/start-review", params={"actor": "财务初审员-陈静"})
        check("进入复核中", r.status_code == 200 and r.json()["status"] == "reviewing",
              r.text[:120])
        wb = c.get(f"/reviews/{doc_id}/workbench").json()
        check("工作台聚合五类数据",
              all(k in wb for k in ("document", "rules", "vouchers", "reviews", "audit")))
        target = next((x for x in wb["rules"] if x["rule_id"] == "DUP_INVOICE"), None)
        if target:
            r = c.post(f"/reviews/rule-results/{target['id']}/status",
                       json={"status": "confirmed", "actor": "财务初审员-陈静",
                             "comment": "发票与上月 BX-2026-0298 完全重复，确认异常"})
            check("重复发票风险项标记为已确认",
                  r.status_code == 200 and r.json()["status"] == "confirmed")
        else:
            check("重复发票风险项标记为已确认", False, "工作台未找到 DUP_INVOICE")

        # ---------------------------------------------------------- 步骤 8
        step(8, "录入批注并退回补充材料")
        comment = FIXTURE["review_comment"]
        r = c.post(f"/reviews/{doc_id}/comments",
                   json={"action": "comment", "actor": "财务初审员-陈静", "comment": comment})
        check("批注写入成功", r.status_code == 201)
        r = c.post(f"/reviews/{doc_id}/decision",
                   json={"action": "return", "actor": "财务主管-赵敏", "comment": comment})
        check("退回补充材料成功且状态 returned",
              r.status_code == 200 and r.json()["status"] == "returned",
              r.text[:150] if r.status_code != 200 else "")

        # ---------------------------------------------------------- 步骤 9
        step(9, "退回后重提：验证审批流闭环与快照版本")
        snaps = c.get(f"/documents/{doc_id}/snapshots").json()
        check("场景二单据已有多版快照", len(snaps) >= 2,
              f"{len(snaps)} 版：{', '.join(s['action'] for s in snaps)}")
        r = c.post(f"/documents/{doc_id}/actions",
                   json={"action": "resubmit", "actor": "李四"})
        check("重新提交成功且状态 submitted",
              r.status_code == 200 and r.json()["status"] == "submitted",
              r.text[:120] if r.status_code != 200 else "")
        r = c.post(f"/rules/evaluate/{doc_id}")
        check("重提后重评估结果仍为 high",
              r.status_code == 200 and r.json()["risk_level"] == "high")
        audit = c.get(f"/reviews/{doc_id}/audit").json()
        actions = [a["action"] for a in audit]
        check("审计覆盖建单/评估/批注/退回/重提",
              all(any(k in a for a in actions) for k in
                  ("document.create", "rules.evaluate", "review.comment",
                   "document.return", "document.resubmit")),
              f"{len(audit)} 条：{', '.join(sorted(set(actions))[:6])} ...")

        # ---------------------------------------------------------- 步骤 10
        step(10, "导出 PDF / Excel 审查报告")
        r = c.post(f"/reports/generate/{doc_id}", params={"actor": "财务主管-赵敏"})
        check("报告归档生成", r.status_code == 200
              and r.json()["report_no"].startswith("RPT-"),
              r.text[:120] if r.status_code != 200 else r.json()["report_no"])
        if r.status_code == 200:
            aid = r.json()["id"]
            pdf = c.get(f"/reports/{aid}/pdf")
            check("PDF 下载成功且非空",
                  pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
                  and len(pdf.content) > 1000, f"{len(pdf.content)} bytes")
            xls = c.get(f"/reports/{aid}/excel")
            check("Excel 下载成功且非空",
                  xls.status_code == 200 and len(xls.content) > 1000,
                  f"{len(xls.content)} bytes")

    # ---------------------------------------------------------- 收尾
    print("\n收尾：恢复 ready 演示数据状态")
    reset("ready")
    print("  已恢复 4 张单据，可直接打开前端演示工作台")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
