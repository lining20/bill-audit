"""「缺凭证 → 未核对」端到端验证（A+B 方案）。

覆盖：
1. 无凭证 → 评级 unverified，且结果面板出现 DOC_VOUCHER_MISSING
2. 有凭证但未解析出价税合计 → 同样 unverified，消息区分两种情况
3. 有凭证且金额一致 → 不再标未核对，走正常 low
4. 无凭证但命中严重风险 → 仍是 high（严重优先于未核对）
5. 重复评估幂等，不会叠加多条完整性结果

运行：PYTHONPATH=. .venv/bin/python tests/test_risk_unverified.py
（默认 BASE=http://127.0.0.1:8000，可用环境变量 BASE_URL 覆盖）
"""
import os
import sys
import uuid

import httpx

from app.db.base import SessionLocal
from app.db.models import (
    AuditLog, Document, DocumentItem, DocumentSnapshot, ReportArchive, Review,
    RuleResult, Voucher, VoucherField,
)

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000")
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name} {detail}")


def create_doc(c, *, subject, amount, payee="北京优质IT服务有限公司", item_name="测试服务费"):
    r = c.post("/documents", params={"actor": "测试脚本"}, json={
        "doc_type": "payment", "applicant": "测试员", "department": "技术部",
        "payee": payee, "amount": amount, "currency": "CNY", "subject": subject,
        "items": [{"name": item_name, "spec": "", "amount": amount}],
    })
    r.raise_for_status()
    return r.json()["id"], r.json()["doc_no"]


def add_voucher(doc_id, fields: dict):
    """直接落一张凭证 + 若干字段，跳过模型调用，保证测试确定性。"""
    with SessionLocal() as db:
        vid = str(uuid.uuid4())
        db.add(Voucher(
            id=vid, document_id=doc_id, file_name="test.png", file_type="image",
            mime_type="image/png", page_count=1, storage_path="tests/fixture/test.png",
            parse_status="done",
        ))
        for name, value in fields.items():
            db.add(VoucherField(
                id=str(uuid.uuid4()), voucher_id=vid, field_name=name,
                field_value=str(value), confidence=0.95, page=1,
                bbox_x1=0, bbox_y1=0, bbox_x2=0, bbox_y2=0,
            ))
        db.commit()
        return vid


def evaluate(c, doc_id):
    r = c.post(f"/rules/evaluate/{doc_id}")
    r.raise_for_status()
    return r.json()


def rule_of(data, rule_id):
    return next((x for x in data["results"] if x["rule_id"] == rule_id), None)


def cleanup(doc_ids):
    with SessionLocal() as db:
        vids = [v.id for v in db.query(Voucher).filter(Voucher.document_id.in_(doc_ids)).all()]
        if vids:
            db.query(VoucherField).filter(VoucherField.voucher_id.in_(vids)).delete(
                synchronize_session=False)
            db.query(Voucher).filter(Voucher.id.in_(vids)).delete(synchronize_session=False)
        for model in (RuleResult, Review, ReportArchive, DocumentItem, DocumentSnapshot):
            db.query(model).filter(model.document_id.in_(doc_ids)).delete(
                synchronize_session=False)
        db.query(AuditLog).filter(AuditLog.target_id.in_(doc_ids)).delete(
            synchronize_session=False)
        db.query(Document).filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)
        db.commit()


def main():
    global passed, failed
    doc_ids = []
    with httpx.Client(base_url=BASE, timeout=60) as c:
        print("=== 1. 无凭证 → 未核对 ===")
        did_a, no_a = create_doc(c, subject="A-无凭证", amount=1000)
        doc_ids.append(did_a)
        data = evaluate(c, did_a)
        missing = rule_of(data, "DOC_VOUCHER_MISSING")
        check("评级为 unverified", data["risk_level"] == "unverified", data["risk_level"])
        check("出现完整性规则结果", missing is not None)
        check("消息说明未附凭证",
              missing and "未附任何凭证" in missing["message"],
              missing["message"] if missing else "-")
        check("完整性结果是提示级", missing and missing["level"] == "info")

        print("=== 2. 有凭证但无价税合计 → 仍未核对 ===")
        did_b, no_b = create_doc(c, subject="B-凭证无金额", amount=2000)
        doc_ids.append(did_b)
        add_voucher(did_b, {"seller": "某酒店", "invoice_no": "99990001"})
        data = rule_of(evaluate(c, did_b), "DOC_VOUCHER_MISSING")
        b_level = c.get(f"/documents/{did_b}").json()["risk_level"]
        check("评级为 unverified", b_level == "unverified", b_level)
        check("消息区分「未解析出价税合计」",
              data and "未解析出价税合计" in data["message"],
              data["message"] if data else "-")
        check("消息带凭证张数", data and "1 张凭证" in data["message"])

        print("=== 3. 凭证金额一致 → 正常低风险，不标未核对 ===")
        did_c, no_c = create_doc(c, subject="C-金额一致", amount=3000)
        doc_ids.append(did_c)
        add_voucher(did_c, {"total_amount": "3000.00", "invoice_no": "99990002"})
        data = evaluate(c, did_c)
        check("不再标记未核对", data["risk_level"] == "low", data["risk_level"])
        check("未出现完整性规则", rule_of(data, "DOC_VOUCHER_MISSING") is None)
        check("金额核对给出提示",
              (rule_of(data, "AMT_DOC_VS_INVOICE") or {}).get("level") == "info")

        print("=== 4. 无凭证但命中严重风险 → 仍为 high ===")
        did_d, no_d = create_doc(c, subject="D-无凭证+供应商异常", amount=5000,
                                 payee="某科技有限公司")
        doc_ids.append(did_d)
        data = evaluate(c, did_d)
        check("严重优先，评级 high", data["risk_level"] == "high", data["risk_level"])
        check("同时保留未核对提示",
              rule_of(data, "DOC_VOUCHER_MISSING") is not None)

        print("=== 5. 重复评估幂等 ===")
        data = evaluate(c, did_a)
        missing_count = sum(1 for x in data["results"] if x["rule_id"] == "DOC_VOUCHER_MISSING")
        check("完整性结果只有一条", missing_count == 1, f"实际 {missing_count} 条")
        check("重评估后评级仍 unverified", data["risk_level"] == "unverified")

        print("=== 6. 已核对单据不受影响（回归锚点）===")
        docs = c.get("/documents", params={"page_size": 50}).json()["items"]
        check("已有演示单据没有被误标未核对",
              all(d["risk_level"] != "unverified" for d in docs if d["id"] not in doc_ids),
              "存在被误标的单据")

    cleanup(doc_ids)
    print(f"\n{passed} 项通过，{failed} 项失败")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
