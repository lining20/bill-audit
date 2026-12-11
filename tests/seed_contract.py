"""为场景一单据补一份合同凭证（走 Fixture，确保 payment_ratio=40% 确定入库）。

运行：.venv/bin/python tests/seed_contract.py
"""
import httpx

BASE = "http://127.0.0.1:8000"


def main():
    with httpx.Client(base_url=BASE, timeout=30) as c:
        r = c.get("/documents", params={"doc_no": "BK-2026-0012"})
        docs = r.json().get("items", [])
        if not docs:
            print("未找到 BK-2026-0012，请先运行 tests/seed_demo.py")
            return
        doc_id = docs[0]["id"]

        vouchers = c.get(f"/vouchers/document/{doc_id}").json()["items"]
        has_contract = any("合同" in v["file_name"] for v in vouchers)
        if has_contract:
            print("合同凭证已存在，跳过")
        else:
            # 上传一个占位文件，文件名含"合同"会触发 Fixture 加载合同字段
            fake_pdf = b"%PDF-1.4\n% fixture placeholder for contract\n"
            r = c.post(
                "/vouchers/upload",
                data={"document_id": doc_id, "page_count": 3},
                files={"file": ("技术服务合同.pdf", fake_pdf, "application/pdf")},
            )
            if r.status_code != 201:
                print("上传失败:", r.text[:200])
                return
            vid = r.json()["id"]
            r = c.post(f"/vouchers/{vid}/parse")
            print(f"合同解析: source={r.json()['source']}, fields={r.json()['field_count']}")
            for f in r.json()["fields"]:
                print(f"  {f['field_name']} = {f['field_value']}")

        # 打印当前全部凭证字段
        print("\n当前凭证字段:")
        for v in c.get(f"/vouchers/document/{doc_id}").json()["items"]:
            print(f"  [{v['file_name']}]")
            for f in v["fields"]:
                print(f"    {f['field_name']} = {f['field_value']}")


if __name__ == "__main__":
    main()
