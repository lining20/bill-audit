"""把场景一的占位 PDF 合同换成真实合同图片，让「合同超额」风险项能高亮定位。

合同类凭证走 Fixture 字段（文本密集、坐标精确），但文件本身是 PNG，
这样工作台可以在原图上叠加 bbox 红框，复现「点风险项 → 框出 40%」的联动效果。

运行：.venv/bin/python tests/seed_contract_image.py
"""
import io

import httpx
from PIL import Image, ImageDraw, ImageFont

BASE = "http://127.0.0.1:8000"
FONT = "/System/Library/Fonts/STHeiti Medium.ttc"
W, H = 1000, 1400


def make_contract_image() -> bytes:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    title_font = ImageFont.truetype(FONT, 34)
    body_font = ImageFont.truetype(FONT, 26)

    d.text((80, 90), "技术服务合同", font=title_font, fill="black")
    d.text((80, 150), "（第 2 页 · 付款条款）", font=body_font, fill="#444444")
    d.line((80, 210, W - 80, 210), fill="#999999", width=2)

    d.text((80, 300), "第四条  合同金额与付款方式", font=body_font, fill="black")

    # 与 fixture 中 payment_ratio 的 bbox [0.15, 0.33, 0.83, 0.39] 对齐
    d.text((160, 470), "付款比例：合同签订后支付合同总金额的 40%",
           font=body_font, fill="black")

    # 与 fixture 中 contract_amount 的 bbox [0.2, 0.48, 0.62, 0.52] 对齐
    d.text((210, 680), "合同总金额：人民币500000.00元",
           font=body_font, fill="black")

    d.text((80, 850), "第五条  服务交付", font=body_font, fill="black")
    d.text((80, 910), "乙方应按约定节点提供市场技术服务成果。",
           font=body_font, fill="#333333")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=30) as c:
        doc_id = c.get("/documents", params={"doc_no": "BK-2026-0012"}).json()["items"][0]["id"]
        vouchers = c.get(f"/vouchers/document/{doc_id}").json()["items"]

        png_contract = next(
            (v for v in vouchers if "合同" in v["file_name"] and v["file_type"] == "png"),
            None,
        )
        if png_contract:
            print("合同图片凭证已存在，跳过替换")
            contract_id = png_contract["id"]
        else:
            old = next((v for v in vouchers if "合同" in v["file_name"]), None)
            if old:
                c.delete(f"/vouchers/{old['id']}")
                print("已移除占位 PDF 合同凭证")

            r = c.post(
                "/vouchers/upload",
                data={"document_id": doc_id, "page_count": 2},
                files={"file": ("技术服务合同.png", make_contract_image(), "image/png")},
            )
            if r.status_code != 201:
                print("上传失败:", r.text[:200])
                return
            contract_id = r.json()["id"]

            r = c.post(f"/vouchers/{contract_id}/parse")
            data = r.json()
            print(f"合同解析: source={data['source']}, fields={data['field_count']}")
            for f in data["fields"]:
                print(f"  {f['field_name']} = {f['field_value']} bbox={f['bbox']}")

        # 重新评估，让规则结果的证据锚点指向新凭证字段
        c.post(f"/rules/evaluate/{doc_id}")
        wb = c.get(f"/reviews/{doc_id}/workbench").json()
        ratios = [
            f for v in wb["vouchers"] if v["id"] == contract_id
            for f in v["fields"] if f["field_name"] == "payment_ratio"
        ]
        print(f"\n合同凭证类型: {next(v['file_type'] for v in wb['vouchers'] if v['id'] == contract_id)}")
        print(f"付款比例锚点: {ratios[0]['id'] if ratios else '未找到'} bbox={ratios[0]['bbox'] if ratios else '-'}")


if __name__ == "__main__":
    main()
