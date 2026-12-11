"""多模态模型适配器：统一抽取接口 + Fixture 降级。

设计要点（来自 2026-12-10 的 probe_vision.py 实测）：
1. response_format=json_object 约束输出，但模型偶发混入多余键 -> 白名单过滤。
2. 偶见空返回 -> 重试 1 次，仍失败则抛异常交上层降级。
3. bbox 返回的是像素坐标 -> 落库前按图片原始宽高归一化为 0-1。
4. key 缺失或 fixture_mode 开启 -> 直接走 Fixture，不调云 API。
"""
import base64
import io
import json
import logging
import re
from dataclasses import dataclass, field

from openai import OpenAI
from PIL import Image

from app.config import settings

logger = logging.getLogger(__name__)

# 允许进入统一锚点契约的字段名白名单（凭证场景）
VOUCHER_FIELD_WHITELIST = {
    "invoice_code", "invoice_no", "total_amount", "tax_amount", "net_amount",
    "invoice_date", "seller", "buyer", "seller_tax_no", "buyer_tax_no",
    "contract_no", "contract_amount", "payment_ratio", "payment_stage",
    "payee_account", "payee_bank", "item_name", "amount", "date", "remarks",
}

# 以图生单场景字段白名单
PREFILL_FIELD_WHITELIST = {
    "doc_type", "doc_no", "applicant", "department", "payee", "bank_account",
    "bank_name", "purpose", "amount", "currency", "date", "contract_no", "items",
}

# 字段名归一化：模型可能用中文或别名
FIELD_ALIASES = {
    "单据类型": "doc_type", "类型": "doc_type",
    "单据编号": "doc_no", "编号": "doc_no",
    "申请人": "applicant", "申请部门": "department", "部门": "department",
    "收款单位": "payee", "收款方": "payee",
    "开户银行": "bank_name", "银行账号": "bank_account", "账号": "bank_account",
    "付款事由": "purpose", "事由": "purpose", "申请事由": "purpose",
    "申请金额": "amount", "金额": "amount", "价税合计": "total_amount",
    "币种": "currency", "申请日期": "date", "日期": "invoice_date",
    "合同编号": "contract_no", "明细": "items", "备注": "remarks",
    "发票代码": "invoice_code", "发票号码": "invoice_no",
    "税额": "tax_amount", "销售方": "seller", "购买方": "buyer",
    "合同金额": "contract_amount", "付款比例": "payment_ratio",
    "付款阶段": "payment_stage", "收款账号": "payee_account",
}

DOC_TYPE_MAP = {
    "对公付款单": "payment", "付款单": "payment",
    "对公付款申请单": "payment", "付款申请单": "payment", "对公付款": "payment",
    "预付款单": "advance", "预付款申请单": "advance", "预付款": "advance",
    "批量付款单": "batch_payment", "批量付款申请单": "batch_payment",
    "费用报销单": "expense", "报销单": "expense", "费用报销": "expense",
    "差旅报销单": "travel", "差旅费报销单": "travel", "差旅报销": "travel",
}

DOC_TYPE_LABELS = {
    "payment": "对公付款单", "advance": "预付款单",
    "batch_payment": "批量付款单", "expense": "费用报销单",
    "travel": "差旅报销单",
}


@dataclass
class ExtractedField:
    """统一锚点契约：字段名、值、置信度、页码、归一化 bbox、原文。"""

    field_name: str
    field_value: str
    confidence: float
    page: int = 1
    bbox: list[float] | None = None
    raw_text: str | None = None


@dataclass
class ExtractionResult:
    fields: list[ExtractedField] = field(default_factory=list)
    source: str = "model"
    warnings: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


def normalize_field_name(name: str) -> str:
    """把模型返回的字段名（可能是中文/别名）归一化为英文契约名。"""
    if name in FIELD_ALIASES:
        return FIELD_ALIASES[name]
    return name


def _client() -> OpenAI:
    return OpenAI(api_key=settings.studio_model_key, base_url=settings.studio_model_url)


def image_to_data_url(image_bytes: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"


def _parse_json(raw: str) -> tuple[dict | None, str]:
    """容错解析：直解 -> 去代码块 -> 截最外层花括号。"""
    if not raw or not raw.strip():
        return None, "empty"
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?|```$", "", cleaned, flags=re.M).strip()
    try:
        obj = json.loads(cleaned)
        return (obj, "ok") if isinstance(obj, dict) else (None, "not_object")
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            return (obj, "braced") if isinstance(obj, dict) else (None, "not_object")
        except json.JSONDecodeError:
            return None, "bad_json"
    return None, "no_json"


def _normalize_bbox(
    bbox, image_size: tuple[int, int] | None
) -> list[float] | None:
    """像素 bbox -> 0-1 归一化；已是 0-1 的原样返回。"""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        coords = [float(v) for v in bbox]
    except (TypeError, ValueError):
        return None
    if all(0 <= v <= 1 for v in coords):
        return [round(v, 4) for v in coords]
    if image_size:
        w, h = image_size
        if w and h:
            norm = [coords[0] / w, coords[1] / h, coords[2] / w, coords[3] / h]
            norm = [min(1.0, max(0.0, v)) for v in norm]
            return [round(v, 4) for v in norm]
    return None


def _call_model(prompt: str, image_bytes: bytes, mime: str, max_tokens: int) -> tuple[dict, list[str]]:
    """调用模型并做重试，返回解析后的 dict 与告警列表。"""
    warnings: list[str] = []
    data_url = image_to_data_url(image_bytes, mime)
    last_status = "empty"

    for attempt in range(2):  # 首次 + 重试 1 次
        try:
            resp = _client().chat.completions.create(
                model=settings.studio_model,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ]}],
                response_format={"type": "json_object"},
                max_tokens=max_tokens,
                timeout=60,
            )
            raw = resp.choices[0].message.content or ""
            obj, status = _parse_json(raw)
            if status in ("braced",):
                warnings.append(f"模型返回需容错解析（{status}）")
            if obj is not None:
                return obj, warnings
            last_status = status
            warnings.append(f"第 {attempt + 1} 次返回异常（{status}），重试")
        except Exception as exc:  # noqa: BLE001 - 适配器需吞掉所有上游异常做降级
            last_status = type(exc).__name__
            warnings.append(f"第 {attempt + 1} 次调用异常（{last_status}），重试")
            logger.warning("model call failed (attempt %d): %s", attempt + 1, exc)

    raise RuntimeError(f"模型连续 2 次未返回有效 JSON（最后状态: {last_status}）")


def _image_size(image_bytes: bytes) -> tuple[int, int] | None:
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            return img.size
    except Exception:  # noqa: BLE001
        return None


def extract_voucher_fields(
    image_bytes: bytes, mime: str, *, doc_type_hint: str | None = None
) -> ExtractionResult:
    """从凭证图片抽取字段锚点，供风控引擎与凭证区使用。"""
    if settings.fixture_mode or not settings.studio_model_key:
        return ExtractionResult(source="fixture", warnings=["当前为 Fixture 模式，未调用云 API"])

    hint = f"这是一张{doc_type_hint}。" if doc_type_hint else ""
    prompt = f"""你是财务单据识别助手。{hint}从图片抽取所有关键财务字段，严格只输出一个 JSON 对象，不要解释文字，不要 markdown 代码块，不要 type 之类的额外键。

JSON 结构：
{{"fields":[{{"name":"字段中文名","value":"字段值","confidence":0到1小数,"bbox":[左,上,右,下],"raw_text":"原文片段"}}]}}

要求：
1. 发票抽：发票代码、发票号码、价税合计、税额、开票日期、销售方、购买方。
2. 合同抽：合同编号、合同金额、付款比例、付款阶段。
3. 银行回单抽：收款账号、收款方。
4. confidence 给每个字段 0-1 置信度。bbox 是像素坐标，无法定位则 null。
5. 只输出 JSON 本身。"""

    obj, warnings = _call_model(prompt, image_bytes, mime, max_tokens=1500)
    size = _image_size(image_bytes)
    raw_fields = obj.get("fields") or []
    if not isinstance(raw_fields, list):
        raw_fields = []

    fields: list[ExtractedField] = []
    for item in raw_fields:
        if not isinstance(item, dict):
            continue
        name = normalize_field_name(str(item.get("name", "")).strip())
        if not name or name not in VOUCHER_FIELD_WHITELIST:
            continue
        value = item.get("value")
        if value is None or value == "":
            continue
        try:
            conf = float(item.get("confidence", 0.8))
        except (TypeError, ValueError):
            conf = 0.8
        conf = min(1.0, max(0.0, conf))
        bbox = _normalize_bbox(item.get("bbox"), size)
        fields.append(ExtractedField(
            field_name=name,
            field_value=str(value),
            confidence=round(conf, 4),
            page=int(item.get("page") or 1),
            bbox=bbox,
            raw_text=item.get("raw_text"),
        ))

    if not fields:
        warnings.append("模型返回中没有命中白名单字段，请检查 prompt 或图片质量")
    return ExtractionResult(fields=fields, source="model", warnings=warnings, raw=obj)


def extract_prefill(
    image_bytes: bytes, mime: str
) -> tuple[ExtractionResult, dict]:
    """从单据图片抽取字段用于预填表单。返回（锚点结果, 预填字典）。"""
    if settings.fixture_mode or not settings.studio_model_key:
        return ExtractionResult(source="fixture", warnings=["Fixture 模式，无预填数据"]), {}

    prompt = """你是财务单据识别助手。从图片中的单据抽取字段，严格只输出一个 JSON 对象，不要解释文字，不要 markdown 代码块，不要 type 之类的额外键。

JSON 结构：
{"doc_type":"单据类型中文名","doc_no":"单据编号","applicant":"申请人","department":"申请部门","payee":"收款单位","bank_account":"银行账号","purpose":"申请事由","amount":数字,"currency":"币种","date":"YYYY-MM-DD","contract_no":"合同编号","confidence":{"字段名":0到1小数}}

要求：
1. amount 是纯数字，不带逗号或货币符号。
2. confidence 给每个字段 0-1 置信度。
3. 没有的字段填 null。只输出 JSON 本身。"""

    obj, warnings = _call_model(prompt, image_bytes, mime, max_tokens=1500)
    size = _image_size(image_bytes)

    # 字段白名单过滤 + 归一化
    prefill: dict[str, Any] = {}
    confidences: dict[str, float] = {}
    conf_raw = obj.get("confidence") or {}
    if not isinstance(conf_raw, dict):
        conf_raw = {}

    for key, value in obj.items():
        if key == "confidence":
            continue
        name = normalize_field_name(key)
        if name not in PREFILL_FIELD_WHITELIST or value in (None, ""):
            continue
        if name == "doc_type":
            mapped = DOC_TYPE_MAP.get(str(value), None)
            if mapped is None:
                warnings.append(f"单据类型「{value}」未匹配到已知类型，请手工确认")
            prefill["doc_type"] = mapped or str(value)
            prefill["doc_type_label"] = str(value)
        elif name == "amount":
            try:
                prefill["amount"] = float(str(value).replace(",", ""))
            except ValueError:
                prefill["amount"] = None
        else:
            prefill[name] = value
        try:
            confidences[name] = float(conf_raw.get(key, conf_raw.get(name, 0.8)))
        except (TypeError, ValueError):
            confidences[name] = 0.8

    # 预填字段也产出锚点（供前端展示置信度，bbox 在预填场景可选）
    fields: list[ExtractedField] = []
    for name, value in prefill.items():
        if name == "doc_type_label":
            continue
        fields.append(ExtractedField(
            field_name=name,
            field_value=str(value),
            confidence=round(confidences.get(name, 0.8), 4),
            bbox=_normalize_bbox(obj.get("bbox"), size),
        ))

    # doc_type 置信度取原始中文键
    if "doc_type" in conf_raw:
        confidences["doc_type"] = float(conf_raw["doc_type"])

    if not prefill:
        warnings.append("模型返回中没有命中白名单字段，无预填数据")
    return ExtractionResult(fields=fields, source="model", warnings=warnings, raw=obj), {
        "values": prefill,
        "confidences": confidences,
    }
