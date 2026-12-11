"""S2 前置验证：deepseek-flash 多模态抽取能力定量探测。

跑 N 次同一张模拟单据图片，统计：
1. JSON 解析成功率（是否稳定按 schema 返回）
2. 关键字段准确率（对照图片真值）
3. bbox 坐标有效率（决定是否需要补 OCR 定位层）
4. 空返回 / 格式污染次数

运行：PYTHONPATH=. .venv/bin/python tests/probe_vision.py
key 从 .env 读取，脚本不打印明文。
"""
import base64
import io
import json
import re

from openai import OpenAI
from PIL import Image, ImageDraw, ImageFont

from app.config import settings

FONT_PATH = "/System/Library/Fonts/STHeiti Medium.ttc"
ROUNDS = 5

TRUTH = {
    "doc_type": "对公付款申请单",
    "doc_no": "FK-2026-0088",
    "department": "市场部",
    "applicant": "张伟",
    "payee": "北京某科技有限公司",
    "purpose": "技术服务费",
    "amount": 500000.0,
    "date": "2026-11-28",
}


def make_sample_bill() -> Image.Image:
    img = Image.new("RGB", (900, 620), "white")
    draw = ImageDraw.Draw(img)
    title_font = ImageFont.truetype(FONT_PATH, 26)
    body_font = ImageFont.truetype(FONT_PATH, 18)
    draw.text((60, 40), "对公付款申请单", font=title_font, fill="black")
    lines = [
        "单据编号：FK-2026-0088",
        "申请部门：市场部",
        "申请人：张伟",
        "收款单位：北京某科技有限公司",
        "开户银行：招商银行北京分行",
        "银行账号：6225 8800 1234 5678",
        "付款事由：技术服务费（Q3 市场推广系统开发）",
        "申请金额（元）：500,000.00",
        "大写金额：人民币伍拾万元整",
        "申请日期：2026-11-28",
        "备注：按合同约定阶段付款",
    ]
    y = 100
    for line in lines:
        draw.text((60, y), line, font=body_font, fill="black")
        y += 42
    return img


def img_to_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


PROMPT = """你是财务单据识别助手。从图片中的付款申请单抽取字段，严格只输出一个 JSON 对象，不要任何解释文字，不要 markdown 代码块。

JSON 结构：
{"doc_type":"单据类型","doc_no":"单据编号","department":"申请部门","applicant":"申请人","payee":"收款单位","bank_account":"银行账号","purpose":"付款事由","amount":数字,"currency":"币种","date":"YYYY-MM-DD","confidence":{"字段名":0到1小数},"anchors":[{"field":"字段名","bbox":[左,上,右,下],"raw_text":"原文片段"}]}

要求：
1. amount 是纯数字，不带逗号或货币符号。
2. confidence 给每个字段 0-1 置信度。
3. anchors.bbox 是字段值在图片上的像素坐标，无法定位则 bbox: null。
4. 没有的字段填 null。只输出 JSON 本身，不要 type 之类的额外键。
"""


def parse_json(raw: str):
    """容错解析：直接 json.loads，失败则截取最外层花括号。"""
    if not raw or not raw.strip():
        return None, "empty"
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?|```$", "", cleaned, flags=re.M).strip()
    try:
        obj = json.loads(cleaned)
        return obj, "ok"
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(cleaned[start : end + 1]), "braced"
        except json.JSONDecodeError:
            return None, "bad_json"
    return None, "no_json"


def field_match(key: str, got) -> bool:
    if got is None:
        return False
    if key == "amount":
        try:
            return abs(float(got) - TRUTH[key]) < 1
        except (TypeError, ValueError):
            return False
    if isinstance(got, str):
        return TRUTH[key] in got or got in TRUTH[key]
    return False


def main():
    img = make_sample_bill()
    data_url = img_to_data_url(img)
    client = OpenAI(api_key=settings.studio_model_key, base_url=settings.studio_model_url)

    stats = {"ok": 0, "braced": 0, "empty": 0, "bad_json": 0, "no_json": 0}
    field_hits = {k: 0 for k in TRUTH}
    anchor_totals, bbox_valid = 0, 0
    total_tokens = 0
    sample_obj = None

    for i in range(ROUNDS):
        try:
            resp = client.chat.completions.create(
                model=settings.studio_model,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ]}],
                response_format={"type": "json_object"},
                max_tokens=1500,
                timeout=60,
            )
            raw = resp.choices[0].message.content or ""
            if resp.usage:
                total_tokens += resp.usage.total_tokens
            obj, status = parse_json(raw)
            stats[status] = stats.get(status, 0) + 1
            if obj:
                if sample_obj is None:
                    sample_obj = obj
                for k in TRUTH:
                    if field_match(k, obj.get(k)):
                        field_hits[k] += 1
                anchors = obj.get("anchors") or []
                anchor_totals += len(anchors)
                bbox_valid += sum(1 for a in anchors if a.get("bbox"))
        except Exception as e:
            stats["bad_json"] += 1
            print(f"第{i+1}轮异常: {type(e).__name__} {str(e)[:80]}")

    print("=== 抽取稳定性（%d 轮）===" % ROUNDS)
    print(f"JSON 解析成功: {stats['ok'] + stats['braced']}/{ROUNDS}  "
          f"(直接{stats['ok']} / 容错{stats['braced']})")
    print(f"空返回: {stats['empty']}  格式错误: {stats['bad_json'] + stats['no_json']}")
    print("=== 关键字段命中（轮数）===")
    for k, v in field_hits.items():
        print(f"  {k:12} {v}/{ROUNDS}")
    print(f"=== 坐标锚点: 平均 {anchor_totals/ROUNDS:.1f} 个/轮, "
          f"bbox 有效率 {bbox_valid}/{anchor_totals} "
          f"({100*bbox_valid/anchor_totals:.0f}%)" if anchor_totals else "=== 无锚点")
    print(f"=== 平均 token: {total_tokens/ROUNDS:.0f}/轮")
    if sample_obj:
        print("=== 样本返回 ===")
        print(json.dumps(sample_obj, ensure_ascii=False, indent=2)[:1500])


if __name__ == "__main__":
    main()
