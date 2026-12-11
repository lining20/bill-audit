"""规则引擎核心：统一契约、注册表、上下文装载、综合评级。

规则实现统一签名：evaluate(ctx: RuleContext) -> RuleResult
新增规则 = 用 @register 装饰后 import 进 RULES，不改引擎主流程。
"""
import json
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Document, MarketPrice, RuleConfig, StandardLimit, SupplierRisk, Voucher,
    VoucherField,
)

RULE_VERSION = "1.1.0"

LEVEL_SEVERE = "severe"
LEVEL_MODERATE = "moderate"
LEVEL_INFO = "info"

# 单据级结论：缺凭证导致金额无法交叉核对，不能等同于「无风险」
RISK_UNVERIFIED = "unverified"
RULE_VOUCHER_MISSING = "DOC_VOUCHER_MISSING"


@dataclass
class RuleResult:
    rule_id: str
    level: str
    message: str
    actual: str | None = None
    threshold: str | None = None
    evidence_refs: list[str] = field(default_factory=list)
    suggestion: str | None = None


@dataclass
class RuleContext:
    """一次评估的输入快照：单据 + 明细 + 凭证字段 + 配置库。"""
    db: Session
    document: Document
    vouchers: list
    fields: list[VoucherField]
    standards: list[StandardLimit]
    market_prices: list[MarketPrice]
    suppliers: list[SupplierRisk]
    configs: list[RuleConfig] = field(default_factory=list)

    def config(self, key: str, default=None):
        """读取可视化配置值，缺省时回退到代码默认值。"""
        for c in self.configs:
            if c.config_key == key:
                try:
                    if c.value_type == "number":
                        return Decimal(str(c.config_value))
                    if c.value_type == "integer":
                        return int(c.config_value)
                    if c.value_type == "json":
                        return json.loads(c.config_value)
                except Exception:  # noqa: BLE001
                    return default
                return c.config_value
        return default

    def config_number(self, key: str, default: Decimal) -> Decimal:
        value = self.config(key, default)
        try:
            return Decimal(str(value))
        except Exception:  # noqa: BLE001
            return default

    def config_int(self, key: str, default: int) -> int:
        value = self.config(key, default)
        try:
            return int(value)
        except Exception:  # noqa: BLE001
            return default

    def field(self, name: str) -> VoucherField | None:
        """按字段名取首个匹配字段。"""
        for f in self.fields:
            if f.field_name == name:
                return f
        return None

    def field_value(self, name: str, default: str | None = None) -> str | None:
        f = self.field(name)
        return f.field_value if f else default

    def fields_named(self, name: str) -> list[VoucherField]:
        """按字段名取全部匹配字段（多张凭证可能有同名字段）。"""
        return [f for f in self.fields if f.field_name == name]

    def field_decimal(self, name: str) -> Decimal | None:
        f = self.field(name)
        if not f or f.field_value is None:
            return None
        try:
            return Decimal(str(f.field_value).replace(",", ""))
        except Exception:  # noqa: BLE001
            return None

    def field_decimals(self, name: str) -> list[Decimal]:
        """汇总用：取全部同名字段的有效数值，跳过无法解析的值。"""
        out: list[Decimal] = []
        for f in self.fields_named(name):
            try:
                out.append(Decimal(str(f.field_value).replace(",", "")))
            except Exception:  # noqa: BLE001
                continue
        return out

    def evidence(self, name: str) -> str | None:
        """返回字段锚点 ID，供前端跳转高亮。"""
        f = self.field(name)
        return f.id if f else None

    def evidences(self, name: str) -> list[str]:
        """返回全部同名字段的锚点 ID。"""
        return [f.id for f in self.fields_named(name)]

    def supplier(self, name: str) -> SupplierRisk | None:
        for s in self.suppliers:
            if name and (name in s.supplier_name or s.supplier_name in name):
                return s
        return None


def load_context(db: Session, doc: Document) -> RuleContext:
    vouchers = list(db.execute(
        select(Voucher).where(Voucher.document_id == doc.id)
    ).scalars().all())
    voucher_ids = [v.id for v in vouchers]
    fields = []
    if voucher_ids:
        fields = list(db.execute(
            select(VoucherField).where(VoucherField.voucher_id.in_(voucher_ids))
        ).scalars().all())
    standards = list(db.execute(select(StandardLimit)).scalars().all())
    market = list(db.execute(select(MarketPrice)).scalars().all())
    suppliers = list(db.execute(select(SupplierRisk)).scalars().all())
    try:
        configs = list(db.execute(select(RuleConfig)).scalars().all())
    except Exception:  # noqa: BLE001 - 配置表尚未创建时回退到代码默认值
        configs = []
    return RuleContext(
        db=db, document=doc, vouchers=vouchers, fields=fields,
        standards=standards, market_prices=market, suppliers=suppliers,
        configs=configs,
    )


# ---- 规则注册表 ----
RULES: list[tuple[str, Callable[[RuleContext], RuleResult | None]]] = []


def register(rule_id: str):
    """装饰器：注册一条规则。"""
    def decorator(fn: Callable[[RuleContext], RuleResult | None]):
        RULES.append((rule_id, fn))
        return fn
    return decorator


def evaluate_all(ctx: RuleContext) -> list[RuleResult]:
    """执行全部已注册规则，过滤掉返回 None 的规则。"""
    results: list[RuleResult] = []
    for rule_id, fn in RULES:
        try:
            result = fn(ctx)
            if result is not None:
                results.append(result)
        except Exception as exc:  # noqa: BLE001 - 单条规则失败不影响整体
            results.append(RuleResult(
                rule_id=rule_id, level=LEVEL_INFO,
                message=f"规则执行异常：{type(exc).__name__}",
                suggestion="检查规则实现或输入数据",
            ))
    return results


def assess_risk_level(results: list[RuleResult]) -> str:
    """综合评级：任一严重→high；中度≥2→medium；中度=1→low；
    缺凭证使金额无法核对→unverified（不冒充「无风险」）；仅提示→low；无→none。"""
    severe = sum(1 for r in results if r.level == LEVEL_SEVERE)
    moderate = sum(1 for r in results if r.level == LEVEL_MODERATE)
    if severe:
        return "high"
    if moderate >= 2:
        return "medium"
    if moderate == 1:
        return "low"
    if any(r.rule_id == RULE_VOUCHER_MISSING for r in results):
        return RISK_UNVERIFIED
    if any(r.level == LEVEL_INFO for r in results):
        return "low"
    return "none"
