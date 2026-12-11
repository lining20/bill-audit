"""S1 端到端验证脚本：需要后端服务已在 127.0.0.1:8000 运行。

运行：.venv/bin/python tests/test_s1_flow.py
"""
import httpx

BASE = "http://127.0.0.1:8000"


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=10) as client:
        payload = {
            "doc_type": "payment",
            "applicant": "张三",
            "department": "市场部",
            "payee": "某科技有限公司",
            "amount": 500000.00,
            "subject": "市场技术服务费",
            "extra": {"contract_no": "HT-2026-0088"},
            "items": [
                {
                    "name": "技术服务费",
                    "spec": "年度市场技术服务",
                    "quantity": 1,
                    "unit_price": 500000.00,
                    "amount": 500000.00,
                    "category": "服务费",
                }
            ],
        }
        created = client.post("/documents", json=payload)
        assert created.status_code == 201, created.text
        doc = created.json()
        doc_id = doc["id"]
        print("创建:", doc["doc_no"], doc["status"], doc["amount"])
        assert doc["status"] == "draft"
        assert len(doc["items"]) == 1

        listing = client.get("/documents", params={"department": "市场部", "page": 1, "page_size": 10})
        assert listing.status_code == 200, listing.text
        print("筛选:", listing.json()["total"], "条")

        detail = client.get(f"/documents/{doc_id}")
        assert detail.status_code == 200
        assert detail.json()["doc_no"] == doc["doc_no"]

        updated = client.put(f"/documents/{doc_id}", json={"subject": "市场技术服务费（已修改）"})
        assert updated.status_code == 200, updated.text
        print("编辑:", updated.json()["subject"])

        added = client.post(
            f"/documents/{doc_id}/items",
            json={"name": "域名续费", "quantity": 1, "unit_price": 1200, "amount": 1200},
        )
        assert added.status_code == 200, added.text
        assert len(added.json()["items"]) == 2
        item_id = added.json()["items"][1]["id"]
        print("加明细:", len(added.json()["items"]), "条")

        changed = client.put(
            f"/documents/{doc_id}/items/{item_id}", json={"amount": 1500}
        )
        assert changed.status_code == 200, changed.text
        print("改明细:", changed.json()["items"][1]["amount"])

        removed = client.delete(f"/documents/{doc_id}/items/{item_id}")
        assert removed.status_code == 200, removed.text
        assert len(removed.json()["items"]) == 1
        print("删明细:", len(removed.json()["items"]), "条")

        submitted = client.post(
            f"/documents/{doc_id}/actions",
            json={"action": "submit", "actor": "zhangsan", "comment": "提交审核"},
        )
        assert submitted.status_code == 200, submitted.text
        print("提交:", submitted.json()["status"])

        illegal = client.put(f"/documents/{doc_id}", json={"subject": "不该改成功"})
        assert illegal.status_code == 400, illegal.text
        print("状态守卫: 待审单据禁止编辑 OK")

        withdrawn = client.post(
            f"/documents/{doc_id}/actions",
            json={"action": "withdraw", "actor": "zhangsan"},
        )
        assert withdrawn.status_code == 200, withdrawn.text
        print("撤回:", withdrawn.json()["status"])

        voided = client.post(
            f"/documents/{doc_id}/actions",
            json={"action": "void", "actor": "zhangsan"},
        )
        assert voided.status_code == 200, voided.text
        print("作废:", voided.json()["status"])

        print("S1 全流程通过")


if __name__ == "__main__":
    main()
