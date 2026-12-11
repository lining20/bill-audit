"""规则配置服务：默认阈值、审批流节点、三张配置库与配置变更审计。

S7：把原本写死在代码 / 种子脚本里的阈值与名录，变成可在页面上维护的数据。
规则引擎运行时通过 RuleContext.config* 读取本表，改动即刻生效（重评估即可）。
"""
import json
import uuid
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog, MarketPrice, RuleConfig, StandardLimit, SupplierRisk,
)

APPROVAL_FLOW_DEFAULT = [
    {"node": 1, "role": "财务初审员", "action": "人机协同复核",
     "condition": "全部待审单据", "sla": "1 个工作日"},
    {"node": 2, "role": "财务主管 / 审批人", "action": "终审",
     "condition": "高风险或金额 ≥ 100,000", "sla": "1 个工作日"},
    {"node": 3, "role": "系统", "action": "生成不可变归档与风险报告",
     "condition": "终审完成", "sla": "实时"},
]

DEFAULT_CONFIGS = [
    ("market_price_tolerance", "0.2", "number", "市场价波动容差",
     "单价偏离基准价区间超过该比例触发预警；0.2 表示 20%。被 STD_MARKET_PRICE 规则读取。"),
    ("invoice_dup_window_days", "90", "integer", "发票查重时间跨度（天）",
     "跨单据查重时只比对窗口内的历史发票；被 DUP_INVOICE 规则读取。"),
    ("anomaly_large_amount", "5000", "number", "非工作日大额消费阈值（元）",
     "被 ANOMALY_PATTERN 规则读取，用于识别非工作日大额消费。"),
    ("approval_flow", json.dumps(APPROVAL_FLOW_DEFAULT, ensure_ascii=False),
     "json", "审批流节点配置",
     "定义复核、终审与归档节点；在工作台与报告中展示当前流转规则。"),
]


def ensure_default_configs(db: Session) -> None:
    """补齐缺失的默认配置，不覆盖用户已修改的值。"""
    existing = set(db.scalars(select(RuleConfig.config_key)).all())
    for key, value, value_type, label, description in DEFAULT_CONFIGS:
        if key in existing:
            continue
        db.add(RuleConfig(
            id=str(uuid.uuid4()), config_key=key, config_value=value,
            value_type=value_type, label=label, description=description,
        ))
    db.commit()


def parsed_config(c: RuleConfig) -> dict:
    value = c.config_value
    if c.value_type == "number":
        try:
            value = float(value)
        except (TypeError, ValueError):
            pass
    elif c.value_type == "integer":
        try:
            value = int(value)
        except (TypeError, ValueError):
            pass
    elif c.value_type == "json":
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            pass
    return {
        "config_key": c.config_key,
        "config_value": value,
        "raw_value": c.config_value,
        "value_type": c.value_type,
        "label": c.label,
        "description": c.description,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def write_audit(db: Session, action: str, key: str, detail: dict,
                actor: str = "admin") -> None:
    db.add(AuditLog(
        id=str(uuid.uuid4()), actor=actor, action=action,
        target_type="config", target_id=key, detail=detail,
    ))


# ---- 阈值配置 ----

def validate_value(value_type: str, raw: str) -> str:
    """按 value_type 校验配置值，返回规范化后的字符串；不合法抛 ValueError。"""
    text = str(raw).strip()
    if value_type == "number":
        try:
            number = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError("必须是数字") from exc
        if number < 0:
            raise ValueError("数值不能为负数")
        return str(number)
    if value_type == "integer":
        try:
            number = int(text)
        except ValueError as exc:
            raise ValueError("必须是整数") from exc
        if number < 0:
            raise ValueError("整数不能为负数")
        return str(number)
    if value_type == "json":
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise ValueError("必须是合法 JSON") from exc
        if not isinstance(parsed, (list, dict)):
            raise ValueError("JSON 必须是对象或数组")
        return json.dumps(parsed, ensure_ascii=False)
    return text


def list_configs(db: Session) -> list[dict]:
    ensure_default_configs(db)
    rows = db.scalars(select(RuleConfig).order_by(RuleConfig.config_key)).all()
    return [parsed_config(c) for c in rows]


def update_config(db: Session, key: str, raw_value: str,
                  actor: str = "admin") -> dict:
    """更新阈值并留审计轨迹；返回更新后的配置。"""
    config = db.scalar(select(RuleConfig).where(RuleConfig.config_key == key))
    if config is None:
        raise LookupError("配置项不存在")
    normalized = validate_value(config.value_type, raw_value)
    old = config.config_value
    if old == normalized:
        return parsed_config(config)
    config.config_value = normalized
    write_audit(db, "config.update", key, {
        "label": config.label, "from": old, "to": normalized,
        "value_type": config.value_type,
    }, actor=actor)
    db.commit()
    db.refresh(config)
    return parsed_config(config)


# ---- 三张配置库 ----

def _money(value) -> float:
    return float(value or 0)


def standard_out(row: StandardLimit) -> dict:
    return {
        "id": row.id, "department": row.department,
        "city_level": row.city_level, "staff_level": row.staff_level,
        "category": row.category,
        "max_amount": _money(row.max_amount),
        "daily_allowance": _money(row.daily_allowance),
    }


def market_out(row: MarketPrice) -> dict:
    return {
        "id": row.id, "item_name": row.item_name, "spec": row.spec,
        "lower_bound": _money(row.lower_bound),
        "upper_bound": _money(row.upper_bound),
    }


def supplier_out(row: SupplierRisk) -> dict:
    return {
        "id": row.id, "supplier_name": row.supplier_name,
        "operating_status": row.operating_status,
        "risk_tags": row.risk_tags or [],
        "account_changed": bool(row.account_changed),
    }


CATALOG = {
    "standards": {
        "model": StandardLimit, "serializer": standard_out,
        "fields": ("department", "city_level", "staff_level", "category",
                   "max_amount", "daily_allowance"),
        "label": "费用标准库",
    },
    "markets": {
        "model": MarketPrice, "serializer": market_out,
        "fields": ("item_name", "spec", "lower_bound", "upper_bound"),
        "label": "市场基准价库",
    },
    "suppliers": {
        "model": SupplierRisk, "serializer": supplier_out,
        "fields": ("supplier_name", "operating_status", "risk_tags",
                   "account_changed"),
        "label": "供应商风险名录",
    },
}


def list_catalog(db: Session, kind: str) -> list[dict]:
    spec = CATALOG[kind]
    rows = db.scalars(select(spec["model"]).order_by(spec["model"].created_at)).all()
    return [spec["serializer"](r) for r in rows]


def _apply_fields(row, spec: dict, payload: dict) -> None:
    for field in spec["fields"]:
        if field not in payload:
            continue
        value = payload[field]
        if field in ("max_amount", "daily_allowance", "lower_bound", "upper_bound"):
            try:
                value = Decimal(str(value))
            except InvalidOperation as exc:
                raise ValueError(f"{field} 必须是数字") from exc
            if value < 0:
                raise ValueError(f"{field} 不能为负数")
        if field == "risk_tags":
            if isinstance(value, str):
                value = [t.strip() for t in value.replace("，", ",").split(",") if t.strip()]
            if not isinstance(value, list):
                raise ValueError("risk_tags 必须是数组")
        if field == "account_changed":
            value = bool(value)
        setattr(row, field, value)


def create_catalog_row(db: Session, kind: str, payload: dict,
                       actor: str = "admin") -> dict:
    spec = CATALOG[kind]
    row = spec["model"](id=str(uuid.uuid4()))
    _apply_fields(row, spec, payload)
    db.add(row)
    write_audit(db, f"config.{kind}.create", kind, {
        "label": spec["label"], "after": spec["serializer"](row),
    }, actor=actor)
    db.commit()
    db.refresh(row)
    return spec["serializer"](row)


def update_catalog_row(db: Session, kind: str, row_id: str, payload: dict,
                       actor: str = "admin") -> dict:
    spec = CATALOG[kind]
    row = db.get(spec["model"], row_id)
    if row is None:
        raise LookupError("记录不存在")
    before = spec["serializer"](row)
    _apply_fields(row, spec, payload)
    write_audit(db, f"config.{kind}.update", row_id, {
        "label": spec["label"], "before": before,
        "after": spec["serializer"](row),
    }, actor=actor)
    db.commit()
    db.refresh(row)
    return spec["serializer"](row)


def delete_catalog_row(db: Session, kind: str, row_id: str,
                       actor: str = "admin") -> None:
    spec = CATALOG[kind]
    row = db.get(spec["model"], row_id)
    if row is None:
        raise LookupError("记录不存在")
    before = spec["serializer"](row)
    db.delete(row)
    write_audit(db, f"config.{kind}.delete", row_id, {
        "label": spec["label"], "before": before,
    }, actor=actor)
    db.commit()


def overview(db: Session) -> dict:
    """配置页总览：阈值 + 三库条数 + 审批流节点。"""
    configs = list_configs(db)
    flow = next((c["config_value"] for c in configs
                 if c["config_key"] == "approval_flow"), [])
    return {
        "configs": configs,
        "approval_flow": flow,
        "counts": {
            "standards": len(list_catalog(db, "standards")),
            "markets": len(list_catalog(db, "markets")),
            "suppliers": len(list_catalog(db, "suppliers")),
        },
    }


def list_audit(db: Session, limit: int = 50) -> list[dict]:
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.target_type == "config")
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()
    return [{
        "id": a.id, "actor": a.actor, "action": a.action,
        "target_id": a.target_id, "detail": a.detail,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    } for a in rows]
