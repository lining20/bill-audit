"""S2 端到端验证：凭证上传 -> 解析 -> 字段锚点，以及以图生单预填。

运行前需后端已启动在 127.0.0.1:8000。
运行：.venv/bin/python tests/test_s2_flow.py
"""
import io
import sys

import httpx
from PIL import Image, ImageDraw, ImageFont

BASE = "http://127.0.0.1:8000"
FONT_PATH = "/System/Library/Fonts/STHeiti Medium.ttc"

passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global passed, failed
    if cond:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name} {detail}")


def make_bill_image() -> bytes:
    img = Image.new("RGB", (900, 620), "white")
    draw = ImageDraw.Draw(img)
    tf = ImageFont.truetype(FONT_PATH, 26)
    bf = ImageFont.truetype(FONT_PATH, 18)
    draw.text((60, 40), "对公付款申请单", font=tf, fill="black")
    lines = [
        "单据编号：FK-2026-0099", "申请部门：销售部", "申请人：李娜",
        "收款单位：上海某某服务中心", "银行账号：6225 8800 9999 8888",
        "付款事由：市场调研服务费", "申请金额：88,800.00",
        "申请日期：2026-12-15",
    ]
    y = 100
    for line in lines:
        draw.text((60, y), line, font=bf, fill="black")
        y += 42
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main():
    global passed, failed
    with httpx.Client(base_url=BASE, timeout=90) as c:
        print("=== 1. 创建测试单据 ===")
        r = c.post("/documents", json={
            "doc_type": "payment", "applicant": "李娜", "department": "销售部",
            "payee": "上海某某服务中心", "amount": 88800,
            "subject": "市场调研服务费", "extra": {}, "items": [],
        })
        check("创建单据", r.status_code == 201, r.text[:200])
        if r.status_code != 201:
            sys.exit(1)
        doc_id = r.json()["id"]
        print(f"  doc_id = {doc_id}")

        print("=== 2. 上传凭证 ===")
        png_bytes = make_bill_image()
        r = c.post(
            "/vouchers/upload",
            data={"document_id": doc_id, "page_count": 1},
            files={"file": ("测试付款申请单.png", png_bytes, "image/png")},
        )
        check("上传凭证", r.status_code == 201, r.text[:200])
        if r.status_code != 201:
            sys.exit(1)
        voucher = r.json()
        vid = voucher["id"]
        check("凭证状态 pending", voucher["parse_status"] == "pending")
        check("文件类型识别为 png", voucher["file_type"] == "png")

        print("=== 3. 触发解析 ===")
        r = c.post(f"/vouchers/{vid}/parse")
        check("解析接口 200", r.status_code == 200, r.text[:200])
        if r.status_code == 200:
            parsed = r.json()
            print(f"  source = {parsed['source']}, field_count = {parsed['field_count']}")
            print(f"  warnings = {parsed['warnings']}")
            check("抽出字段 > 0", parsed["field_count"] > 0)
            check("解析状态 parsed", parsed["parse_status"] == "parsed")
            if parsed["fields"]:
                f0 = parsed["fields"][0]
                print(f"  样本字段: {f0['field_name']}={f0['field_value']} conf={f0['confidence']} bbox={f0['bbox']}")
                check("置信度在 0-1", 0 <= f0["confidence"] <= 1)
                bbox = f0["bbox"]
                check("bbox 归一化 0-1", bbox is None or all(0 <= v <= 1 for v in bbox), str(bbox))

        print("=== 4. 查询凭证列表 ===")
        r = c.get(f"/vouchers/document/{doc_id}")
        check("列表接口 200", r.status_code == 200, r.text[:200])
        if r.status_code == 200:
            data = r.json()
            check("列表含 1 条凭证", data["total"] == 1)
            check("列表含字段锚点", len(data["items"][0]["fields"]) > 0)

        print("=== 5. 以图生单预填 ===")
        r = c.post(
            "/vouchers/prefill",
            files={"file": ("单据图片.png", png_bytes, "image/png")},
        )
        check("预填接口 200", r.status_code == 200, r.text[:300])
        if r.status_code == 200:
            pre = r.json()
            print(f"  success = {pre['success']}, source = {pre['source']}")
            print(f"  message = {pre['message']}")
            print(f"  warnings = {pre['warnings']}")
            if pre["doc_type"]:
                print(f"  单据类型: {pre['doc_type']['label']} ({pre['doc_type']['doc_type']})")
            for f in pre["fields"]:
                mark = " [低置信度]" if f["low_confidence"] else ""
                print(f"    {f['label']}: {f['value']} (conf={f['confidence']}){mark}")
            check("预填成功", pre["success"] is True)
            check("至少有字段", len(pre["fields"]) > 0)
            check("单据类型命中", pre["doc_type"] is not None)
            check("金额字段命中", any(f["field"] == "amount" for f in pre["fields"]))

        print("=== 6. 下载原件 ===")
        r = c.get(f"/vouchers/{vid}/file")
        check("下载原件 200", r.status_code == 200, r.text[:100])

        print("=== 7. 删除凭证 ===")
        r = c.delete(f"/vouchers/{vid}")
        check("删除凭证 204", r.status_code == 204, r.text[:100])

    print(f"\n=== 结果: {passed} 通过, {failed} 失败 ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
