"""S3 端到端验证：规则引擎 + 评级 + 结果落库。

运行前：先跑 seed_rules.py、seed_demo.py、seed_vouchers.py、seed_contract.py。
运行：.venv/bin/python tests/test_s3_flow.py
"""
import sys

import httpx

BASE = "http://127.0.0.1:8000"
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name} {detail}")


def doc_id_by_no(c, doc_no):
    r = c.get("/documents", params={"doc_no": doc_no})
    items = r.json().get("items", [])
    return items[0]["id"] if items else None


def main():
    global passed, failed
    with httpx.Client(base_url=BASE, timeout=60) as c:
        print("=== 1. 场景一规则评估 ===")
        did = doc_id_by_no(c, "BK-2026-0012")
        check("场景一单据存在", did is not None)
        if not did:
            sys.exit(1)

        r = c.post(f"/rules/evaluate/{did}")
        check("评估接口 200", r.status_code == 200, r.text[:200])
        if r.status_code != 200:
            sys.exit(1)
        data = r.json()
        print(f"  评级={data['risk_level']} 规则数={data['result_count']} 版本={data['rule_version']}")
        check("综合评级 high", data["risk_level"] == "high")
        check("规则版本标识", data["rule_version"] == "1.1.0")

        rules = {x["rule_id"]: x for x in data["results"]}
        for rid in ["AMT_DOC_VS_INVOICE", "AMT_ITEMS_VS_TOTAL", "AMT_CONTRACT_PAYMENT", "SUPPLIER_RISK"]:
            check(f"命中 {rid}", rid in rules)

        contract = rules.get("AMT_CONTRACT_PAYMENT", {})
        check("合同超额为严重", contract.get("level") == "severe")
        check("超额金额正确", "300,000.00" in contract.get("message", ""))
        check("合同规则带证据锚点", len(contract.get("evidence_refs", [])) >= 2)

        supplier = rules.get("SUPPLIER_RISK", {})
        check("供应商风险为严重", supplier.get("level") == "severe")
        check("供应商命中经营异常", "经营异常" in supplier.get("message", ""))

        invoice = rules.get("AMT_DOC_VS_INVOICE", {})
        check("金额一致为提示级", invoice.get("level") == "info")
        check("金额规则带证据锚点", len(invoice.get("evidence_refs", [])) >= 1)

        print("=== 2. 结果落库与查询 ===")
        r = c.get(f"/rules/results/{did}")
        check("查询结果 200", r.status_code == 200, r.text[:200])
        if r.status_code == 200:
            result_data = r.json()
            check("落库数量一致", result_data["total"] == data["result_count"])
            check("结果含状态字段", all("status" in x for x in result_data["items"]))

        print("=== 3. 单据风险等级同步 ===")
        r = c.get(f"/documents/{did}")
        check("单据等级同步为 high", r.json().get("risk_level") == "high")

        print("=== 4. 幂等性：重跑不叠加 ===")
        r2 = c.post(f"/rules/evaluate/{did}")
        check("重跑结果数不变", r2.json()["result_count"] == data["result_count"])
        r3 = c.get(f"/rules/results/{did}")
        check("重跑后落库数不变", r3.json()["total"] == data["result_count"])

        print("=== 5. 正常单据不误报 ===")
        # 用供应商正常、合同无超额的单据测试
        r = c.post("/documents", json={
            "doc_type": "payment", "applicant": "王五", "department": "技术部",
            "payee": "北京优质IT服务有限公司", "amount": 50000,
            "subject": "技术服务费", "extra": {}, "items": [],
        })
        if r.status_code == 201:
            clean_id = r.json()["id"]
            r = c.post(f"/rules/evaluate/{clean_id}")
            clean = r.json()
            print(f"  正常单据评级={clean['risk_level']} 规则数={clean['result_count']}")
            check("正常单据无严重项", all(
                x["level"] != "severe" for x in clean["results"]
            ))
            check("正常单据评级非 high", clean["risk_level"] != "high")
        else:
            check("创建正常单据", False, r.text[:200])

    print(f"\n=== 结果: {passed} 通过, {failed} 失败 ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
