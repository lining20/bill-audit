"""为演示单据补上凭证附件并解析，供前端展示字段锚点效果。

运行：.venv/bin/python tests/seed_vouchers.py
可重复运行：已有凭证的单据会跳过。
"""
import io

import httpx
from PIL import Image, ImageDraw, ImageFont

BASE = "http://127.0.0.1:8000"
FONT_PATH = "/System/Library/Fonts/STHeiti Medium.ttc"


def make_invoice_image() -> bytes:
    """生成一张模拟增值税发票图片。"""
    img = Image.new("RGB", (1000, 620), "white")
    d = ImageDraw.Draw(img)
    tf = ImageFont.truetype(FONT_PATH, 26)
    bf = ImageFont.truetype(FONT_PATH, 19)
    d.text((60, 40), "增值税专用发票", font=tf, fill="black")
    lines = [
        "发票代码：044002300111", "发票号码：00987654",
        "开票日期：2026年11月28日",
        "购买方：某某集团有限公司", "销售方：某科技有限公司",
        "项目名称：技术服务费",
        "税额：¥28301.89",
        "价税合计（大写）伍拾万元整  ¥500000.00",
    ]
    y = 110
    for line in lines:
        d.text((60, y), line, font=bf, fill="black")
        y += 55
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main():
    with httpx.Client(base_url=BASE, timeout=90) as c:
        # 找场景一高风险单据
        r = c.get("/documents", params={"doc_no": "BK-2026-0012"})
        docs = r.json().get("items", [])
        if not docs:
            print("未找到 BK-2026-0012，请先运行 tests/seed_demo.py")
            return
        doc = docs[0]
        doc_id = doc["id"]

        existing = c.get(f"/vouchers/document/{doc_id}").json()
        if existing["total"] > 0:
            print(f"单据 {doc['doc_no']} 已有 {existing['total']} 条凭证，跳过")
            return

        print(f"给单据 {doc['doc_no']} 添加凭证...")
        r = c.post(
            "/vouchers/upload",
            data={"document_id": doc_id, "page_count": 1},
            files={"file": ("增值税专用发票.png", make_invoice_image(), "image/png")},
        )
        if r.status_code != 201:
            print("上传失败:", r.text[:200])
            return
        vid = r.json()["id"]

        r = c.post(f"/vouchers/{vid}/parse")
        data = r.json()
        print(f"解析完成: source={data['source']}, fields={data['field_count']}")
        print(f"warnings: {data['warnings']}")
        for f in data["fields"][:5]:
            print(f"  {f['field_name']} = {f['field_value']} ({f['confidence']:.2f})")


if __name__ == "__main__":
    main()
