"""生成用于「以图生单 / 凭证识别」测试的单据图片。

覆盖的测试点：
1. 增值税专用发票（服务费 320,000）—— 大额、正常单
2. 增值税专用发票（连号发票号）—— 触发连号识别
3. 增值税普通发票（餐饮 4,800）—— 小额、费用类
4. 差旅费报销单（住宿 1,200/晚）—— 触发费用标准超标
5. 对公付款申请单（580,000）—— 大额整数、付款类
6. 市场推广服务协议（付款条款页）—— 合同金额与付款比例
7. 重复发票（与第 1 张同号、金额不同）—— 触发重复发票 + 金额不一致

注意：文件名里刻意不含「合同 / contract」，避免被凭证服务判为 Fixture 直接返回固定字段；
全部输出 PNG，走真实的模型识别链路。

运行：.venv/bin/python tests/make_test_bills.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent.parent / "samples" / "bills"
BOLD = "/System/Library/Fonts/STHeiti Medium.ttc"
LIGHT = "/System/Library/Fonts/STHeiti Light.ttc"

W, H = 1240, 1754
BLACK = "#1a1a1a"
GRAY = "#666666"
LINE = "#b8b8b8"
RED = "#b02a2a"


def font(size: int, bold: bool = True):
    return ImageFont.truetype(BOLD if bold else LIGHT, size)


def text(d, xy, s, size=28, bold=True, fill=BLACK, anchor=None):
    d.text(xy, s, font=font(size, bold), fill=fill, anchor=anchor)


def hline(d, y, x1=70, x2=W - 70, fill=LINE, width=2):
    d.line((x1, y, x2, y), fill=fill, width=width)


def label_value(d, x, y, label, value, label_w=170, size=27):
    text(d, (x, y), label, size=size - 2, bold=False, fill=GRAY)
    text(d, (x + label_w, y), value, size=size)


def seal(d, cx, cy, r=92, title="发票专用章"):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=RED, width=4)
    text(d, (cx, cy - 16), title, size=24, fill=RED, anchor="mm")
    text(d, (cx, cy + 22), "（测试样例）", size=20, fill=RED, anchor="mm")


def new_page(height=H):
    img = Image.new("RGB", (W, height), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((40, 40, W - 40, height - 40), outline=LINE, width=3)
    return img, d


def invoice(path, *, title, code, number, buyer, seller, item, qty, price,
            amount, tax_rate, tax, total, date, remark="本次测试样例，不作为报销凭证",
            color=RED):
    """发票版式：金额列统一右对齐，避免长数字互相压字。"""
    height = 1080
    img, d = new_page(height)
    text(d, (W // 2, 84), title, size=44, fill=color, anchor="mm")
    text(d, (110, 132), f"发票代码：{code}", size=24, bold=False, fill=GRAY)
    text(d, (660, 130), f"发票号码：{number}", size=26, fill=color)
    text(d, (110, 176), f"开票日期：{date}", size=24, bold=False, fill=GRAY)
    hline(d, 212)

    text(d, (110, 240), "购买方", size=28, fill=GRAY)
    label_value(d, 240, 238, "名称：", buyer)
    label_value(d, 240, 282, "纳税人识别号：", "91110108MA01TEST8X")
    hline(d, 330)

    text(d, (110, 356), "销售方", size=28, fill=GRAY)
    label_value(d, 240, 354, "名称：", seller)
    label_value(d, 240, 398, "纳税人识别号：", "91310115MA1TEST66K")
    label_value(d, 240, 442, "地址、电话：", "上海市浦东新区某路 88 号 021-68880000", label_w=200)
    hline(d, 492)

    # 明细表：名称 / 数量 / 单价 / 金额 / 税率，数值列右对齐
    x_name, x_qty, x_price, x_amount, x_rate = 120, 620, 780, 980, 1110
    head_y = 518
    text(d, (x_name, head_y), "货物或应税劳务名称", size=23, fill=GRAY)
    text(d, (x_qty, head_y), "数量", size=23, fill=GRAY, anchor="ra")
    text(d, (x_price, head_y), "单价", size=23, fill=GRAY, anchor="ra")
    text(d, (x_amount, head_y), "金额", size=23, fill=GRAY, anchor="ra")
    text(d, (x_rate, head_y), "税率", size=23, fill=GRAY, anchor="ra")
    hline(d, head_y + 38)

    row_y = 582
    text(d, (x_name, row_y), item, size=25)
    text(d, (x_qty, row_y), qty, size=25, anchor="ra")
    text(d, (x_price, row_y), price, size=25, anchor="ra")
    text(d, (x_amount, row_y), amount, size=25, anchor="ra")
    text(d, (x_rate, row_y), tax_rate, size=25, anchor="ra")
    hline(d, row_y + 46)

    text(d, (x_name, 654), "合计", size=25, fill=GRAY)
    text(d, (950, 654), f"¥ {amount}", size=25, anchor="ra")
    text(d, (x_rate, 654), f"¥ {tax}", size=23, fill=GRAY, anchor="ra")
    hline(d, 698)

    text(d, (110, 726), "价税合计（大写）", size=25, fill=GRAY)
    text(d, (400, 724), f"人民币 {total[0]}", size=29)
    text(d, (1110, 776), f"（小写）¥ {total[1]}", size=30, anchor="ra")
    hline(d, 816)

    text(d, (110, 842), f"备注：{remark}", size=23, bold=False, fill=GRAY)
    text(d, (110, 884), "收款人：李静    复核：王强    开票人：张敏", size=23, bold=False, fill=GRAY)

    seal(d, 960, 950, r=80)
    text(d, (110, 1000), "本图片由测试脚本生成，仅用于系统 OCR 演练", size=20, bold=False, fill="#aaaaaa")
    img.save(path, "PNG")
    return path


def travel_form(path):
    height = 1180
    img, d = new_page(height)
    text(d, (W // 2, 90), "差旅费报销单", size=46, anchor="mm")
    text(d, (110, 150), "报销部门：销售部        报销人：张三        日期：2026-12-05",
         size=25, bold=False, fill=GRAY)
    hline(d, 200)

    label_value(d, 110, 232, "出差事由：", "上海客户现场支持（12/01 - 12/03）", label_w=180)
    label_value(d, 110, 276, "单据编号：", "CL-2026-1201", label_w=180)

    x_item, x_detail, x_qty, x_price, x_amount = 110, 330, 830, 960, 1110
    head_y = 340
    for x, h, anchor in [(x_item, "费用项目", None), (x_detail, "明细", None),
                         (x_qty, "数量", "ra"), (x_price, "单价", "ra"), (x_amount, "金额", "ra")]:
        text(d, (x, head_y), h, size=24, fill=GRAY, anchor=anchor)
    hline(d, head_y + 40)

    rows = [
        ("城市间交通", "高铁二等座（京沪往返）", "2", "553.00", "1,106.00"),
        ("住宿费", "上海某商务酒店 2 晚", "2", "1,200.00", "2,400.00"),
        ("市内交通", "出租车 / 网约车", "1", "320.00", "320.00"),
        ("伙食补助", "出差补助 3 天", "3", "100.00", "300.00"),
    ]
    y = head_y + 70
    for r in rows:
        text(d, (x_item, y), r[0], size=25)
        text(d, (x_detail, y), r[1], size=24, bold=False)
        text(d, (x_qty, y), r[2], size=24, anchor="ra")
        text(d, (x_price, y), r[3], size=24, anchor="ra")
        text(d, (x_amount, y), r[4], size=24, anchor="ra")
        y += 58
        hline(d, y - 14)

    text(d, (x_item, y + 22), "合计金额（大写）：人民币肆仟壹佰贰拾陆元整", size=26)
    text(d, (x_amount, y + 24), "¥ 4,126.00", size=32, anchor="ra")
    hline(d, y + 84)

    text(d, (110, y + 116), "附：住宿发票 1 张、火车票 2 张、出租车票 3 张", size=25, bold=False)
    text(d, (110, y + 170), "审批意见：", size=25, fill=GRAY)
    d.rectangle((250, y + 166, 1100, y + 296), outline=LINE, width=2)

    text(d, (840, height - 90), "报销人签字：张三", size=24, bold=False, fill=GRAY)
    img.save(path, "PNG")
    return path


def payment_form(path):
    height = 1240
    img, d = new_page(height)
    text(d, (W // 2, 96), "对公付款申请单", size=46, anchor="mm")
    text(d, (110, 156), "申请日期：2026-12-08        编号：FK-2026-1208", size=25, bold=False, fill=GRAY)
    hline(d, 204)

    rows = [
        ("申请部门", "技术部"),
        ("申请人", "王五"),
        ("收款单位", "某某信息技术有限公司"),
        ("开户银行", "招商银行上海分行营业部"),
        ("银行账号", "6225 8888 0000 1234"),
        ("付款用途", "系统集成项目二期服务费"),
        ("协议编号", "HT-2026-1108"),
    ]
    y = 246
    for k, v in rows:
        text(d, (110, y), k, size=27, fill=GRAY)
        text(d, (330, y), v, size=27)
        hline(d, y + 48)
        y += 62

    text(d, (110, y + 26), "付款金额（大写）", size=27, fill=GRAY)
    text(d, (420, y + 22), "人民币伍拾捌万元整", size=33)
    text(d, (1110, y + 26), "（小写）¥ 580,000.00", size=30, anchor="ra")
    hline(d, y + 90)

    text(d, (110, y + 124), "付款方式：电汇        付款类型：一次性付款", size=26)
    text(d, (110, y + 174), "审批流转：申请人 → 部门负责人 → 财务初审 → 财务主管",
         size=24, bold=False, fill=GRAY)

    for i, (role, name) in enumerate([("部门负责人", "刘洋"), ("财务初审", "陈静"), ("财务主管", "赵敏")]):
        x = 130 + i * 350
        d.rectangle((x, y + 226, x + 300, y + 356), outline=LINE, width=2)
        text(d, (x + 150, y + 250), role, size=24, fill=GRAY, anchor="mm")
        text(d, (x + 150, y + 308), name, size=30, anchor="mm")

    img.save(path, "PNG")
    return path


def agreement(path):
    img, d = new_page()
    text(d, (W // 2, 110), "市场推广服务协议", size=44, anchor="mm")
    text(d, (W // 2, 165), "（第 2 页 · 价款与付款）", size=26, bold=False, fill=GRAY)
    hline(d, 210)

    lines = [
        ("第三条  服务内容", 26),
        ("乙方为甲方提供品牌推广、活动策划与新媒体投放服务，服务周期自 2026 年 12 月", 0),
        ("10 日起至 2027 年 6 月 9 日止，共计六个月。", 0),
        ("", 0),
        ("第四条  协议价款", 26),
        ("合同总金额：人民币500000.00元（大写：伍拾万元整），已含税。", 0),
        ("付款比例：协议签订后 5 个工作日内支付合同总金额的 40%，", 0),
        ("其余款项按季度验收后分期支付。", 0),
        ("", 0),
        ("第五条  违约责任", 26),
        ("任一方未按约定履行义务，应向对方支付合同总金额 10% 的违约金；", 0),
        ("因违约造成损失超过违约金的，应就超出部分另行赔偿。", 0),
        ("", 0),
        ("第六条  其他约定", 26),
        ("本协议一式两份，甲乙双方各执一份，自双方盖章之日起生效。", 0),
    ]
    y = 280
    for content, size in lines:
        if content == "":
            y += 26
            continue
        text(d, (110, y), content, size=size or 26, bold=bool(size))
        y += 56 if size else 50

    hline(d, H - 330)
    text(d, (140, H - 290), "甲方（盖章）：某某科技有限公司", size=26, bold=False)
    text(d, (700, H - 290), "乙方（盖章）：某某文化传媒有限公司", size=26, bold=False)
    text(d, (140, H - 220), "签订日期：2026 年 12 月 09 日", size=26, bold=False)
    img.save(path, "PNG")
    return path


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    made = []

    made.append(invoice(
        OUT_DIR / "01_增值税专用发票_技术服务费_320000.png",
        title="增值税专用发票",
        code="011002600111", number="12345678",
        buyer="某某科技有限公司",
        seller="某某信息技术服务有限公司",
        item="*信息技术服务*系统运维服务费", qty="1", price="320,000.00",
        amount="320,000.00", tax_rate="6%", tax="19,200.00",
        total=("叁拾叁万玖仟贰佰元整", "339,200.00"),
        date="2026年12月06日",
    ))

    made.append(invoice(
        OUT_DIR / "02_增值税专用发票_连号_158000.png",
        title="增值税专用发票",
        code="011002600111", number="12345679",
        buyer="某某科技有限公司",
        seller="某某信息技术服务有限公司",
        item="*信息技术服务*数据治理服务费", qty="1", price="158,000.00",
        amount="158,000.00", tax_rate="6%", tax="9,480.00",
        total=("壹拾陆万柒仟肆佰捌拾元整", "167,480.00"),
        date="2026年12月06日",
    ))

    made.append(invoice(
        OUT_DIR / "03_增值税普通发票_餐饮_4800.png",
        title="增值税普通发票",
        code="031002600222", number="87654321",
        buyer="某某科技有限公司",
        seller="某某餐饮管理有限公司",
        item="*餐饮服务*业务招待餐费", qty="1", price="4,800.00",
        amount="4,800.00", tax_rate="6%", tax="288.00",
        total=("伍仟零捌拾捌元整", "5,088.00"),
        date="2026年12月04日",
    ))

    made.append(travel_form(OUT_DIR / "04_差旅费报销单_住宿超标.png"))
    made.append(payment_form(OUT_DIR / "05_对公付款申请单_580000.png"))
    made.append(agreement(OUT_DIR / "06_市场推广服务协议_付款条款.png"))

    made.append(invoice(
        OUT_DIR / "07_重复发票_同号不同额_350000.png",
        title="增值税专用发票",
        code="011002600111", number="12345678",
        buyer="某某科技有限公司",
        seller="某某信息技术服务有限公司",
        item="*信息技术服务*系统运维服务费（二次开票）", qty="1", price="350,000.00",
        amount="350,000.00", tax_rate="6%", tax="21,000.00",
        total=("叁拾柒万壹仟元整", "371,000.00"),
        date="2026年12月07日",
    ))

    for path in made:
        print(f"{path.name}  {path.stat().st_size // 1024} KB")
    print(f"\n共 {len(made)} 张，输出目录：{OUT_DIR}")


if __name__ == "__main__":
    main()
