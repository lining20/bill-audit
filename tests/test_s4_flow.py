"""S4 审核工作台端到端验证：风险项标记、批注、审批流转、审计与联动数据。"""
import httpx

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
    global PASS, FAIL
    with httpx.Client(base_url=BASE, timeout=30) as c:
        # 1. 创建一张独立的测试单据（不污染演示用的场景一）
        payload = {
            "doc_type": "payment",
            "applicant": "S4测试员",
            "department": "财务部",
            "payee": "测试供应商",
            "amount": 12000,
            "currency": "CNY",
            "subject": "S4 审核工作台流程验证",
            "items": [
                {"name": "技术服务", "spec": "测试", "quantity": 1,
                 "unit_price": 12000, "amount": 12000, "category": "服务"}
            ],
        }
        r = c.post("/documents", json=payload)
        check("创建测试单据", r.status_code == 201, r.text[:200])
        doc_id = r.json()["id"]

        # 申请人提交单据，之后才进入财务审核环节
        r = c.post(
            f"/documents/{doc_id}/actions",
            json={"action": "submit", "actor": "finance-user"},
        )
        check("提交测试单据", r.status_code == 200, r.text[:200])

        # 2. 触发规则评估，拿到可标记的风险项
        r = c.post(f"/rules/evaluate/{doc_id}")
        check("规则评估", r.status_code == 200, r.text[:200])
        results = r.json().get("results", [])
        check("评估产生规则结果", len(results) > 0, f"count={len(results)}")
        if not results:
            print("  无规则结果，后续标记类用例跳过")
            return

        # 3. 工作台聚合接口：一次拉齐单据/规则/凭证/复核/审计
        r = c.get(f"/reviews/{doc_id}/workbench")
        check("工作台聚合接口", r.status_code == 200, r.text[:200])
        wb = r.json()
        check("聚合含单据详情", wb.get("document", {}).get("id") == doc_id)
        check("聚合含规则结果", len(wb.get("rules", [])) == len(results))
        check("聚合含凭证数组", isinstance(wb.get("vouchers", []), list))
        check("聚合含复核轨迹", isinstance(wb.get("reviews", []), list))
        check("聚合含审计轨迹", isinstance(wb.get("audit", []), list))

        # 4. 风险项状态标记：已确认 / 已忽略
        first = wb["rules"][0]
        r = c.post(
            f"/reviews/rule-results/{first['id']}/status",
            json={"status": "confirmed", "actor": "finance-reviewer",
                  "comment": "已核对原始合同，确认异常"},
        )
        check("标记风险项为已确认", r.status_code == 200, r.text[:200])
        check("标记状态回写", r.json().get("status") == "confirmed")

        if len(wb["rules"]) > 1:
            second = wb["rules"][1]
            r = c.post(
                f"/reviews/rule-results/{second['id']}/status",
                json={"status": "ignored", "actor": "finance-reviewer"},
            )
            check("标记风险项为已忽略", r.status_code == 200, r.text[:200])

        r = c.post(
            f"/reviews/{doc_id}/comments",
            json={"action": "comment", "actor": "finance-reviewer",
                  "comment": "已联系申请人核实，等待补充说明"},
        )
        check("录入复核批注", r.status_code == 201, r.text[:200])

        # 5. 重评估不应冲掉人工标记
        r = c.post(f"/rules/evaluate/{doc_id}")
        check("重新评估", r.status_code == 200, r.text[:200])
        r = c.get(f"/rules/results/{doc_id}")
        statuses = {x["rule_id"]: x["status"] for x in r.json()["items"]}
        check("重评估保留人工标记", statuses.get(first["rule_id"]) == "confirmed",
              f"statuses={statuses}")

        # 6. 审批流转：开始复核 → 退回 → 重新提交 → 通过
        r = c.post(f"/reviews/{doc_id}/start-review?actor=finance-reviewer")
        check("切换为复核中", r.status_code == 200, r.text[:200])
        check("复核中状态", r.json().get("status") == "reviewing")

        r = c.post(
            f"/reviews/{doc_id}/decision",
            json={"action": "return", "actor": "finance-reviewer"},
        )
        check("退回缺少意见被拦截", r.status_code == 400, r.text[:200])

        r = c.post(
            f"/reviews/{doc_id}/decision",
            json={"action": "return", "actor": "finance-reviewer",
                  "comment": "请补充合同原件后重新提交"},
        )
        check("退回补充材料", r.status_code == 200, r.text[:200])
        check("退回后状态", r.json().get("status") == "returned")

        r = c.post(
            f"/documents/{doc_id}/actions",
            json={"action": "resubmit", "actor": "finance-user"},
        )
        check("补充后重新提交", r.status_code == 200, r.text[:200])
        check("重提后状态", r.json().get("status") == "submitted")

        r = c.post(
            f"/reviews/{doc_id}/decision",
            json={"action": "approve", "actor": "finance-manager",
                  "comment": "材料已补齐，同意付款"},
        )
        check("审批通过", r.status_code == 200, r.text[:200])
        decision = r.json()
        check("通过后状态", decision.get("status") == "approved")
        fp = decision.get("snapshot_fingerprint")
        check("生成归档快照指纹", bool(fp) and len(fp) == 64, f"fp={fp}")

        # 7. 状态机守卫：终审后不可再审批
        r = c.post(
            f"/reviews/{doc_id}/decision",
            json={"action": "approve", "actor": "finance-manager", "comment": "重复审批"},
        )
        check("终审后重复审批被拦截", r.status_code == 400, r.text[:200])

        # 8. 审计轨迹与复核轨迹完整
        r = c.get(f"/reviews/{doc_id}/audit")
        check("审计轨迹查询", r.status_code == 200, r.text[:200])
        actions = [x["action"] for x in r.json()]
        for expected in ("review.comment", "review.rule_status", "review.return",
                         "document.resubmit", "review.approve"):
            check(f"审计含 {expected}", expected in actions, f"actions={actions}")

        check("审计记录带快照指纹",
              bool(fp) and any(x.get("snapshot_fingerprint") == fp for x in r.json()))

        wb2 = c.get(f"/reviews/{doc_id}/workbench").json()
        review_actions = [x["action"] for x in wb2["reviews"]]
        check("复核轨迹含批注", "comment" in review_actions)
        check("复核轨迹含审批", "approve" in review_actions)
        check("单据状态同步为已通过", wb2["document"]["status"] == "approved")

        # 9. 联动数据校验：场景一的证据锚点能在凭证字段中找到
        r = c.get("/documents?doc_no=BK-2026-0012")
        demo_id = r.json()["items"][0]["id"]
        wb3 = c.get(f"/reviews/{demo_id}/workbench").json()
        field_ids = {f["id"] for v in wb3["vouchers"] for f in v["fields"]}
        refs = {ref for rule in wb3["rules"] for ref in rule["evidence_refs"]}
        check("场景一规则证据锚点非空", len(refs) > 0, f"refs={refs}")
        check("证据锚点可定位到凭证字段", refs.issubset(field_ids),
              f"missing={refs - field_ids}")

    print(f"\n结果: {PASS} 通过 / {FAIL} 失败")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
