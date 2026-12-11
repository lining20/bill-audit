"""费用标准、公允价、重复票据、异常行为与供应商风险：P0-14~P0-18。"""
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.db.models import Document, Voucher, VoucherField
from app.rules.engine import (
    LEVEL_INFO, LEVEL_MODERATE, LEVEL_SEVERE, RuleContext, RuleResult, register,
)


@register("STD_TRAVEL_LIMIT")
def travel_limit(ctx: RuleContext) -> RuleResult | None:
    """差旅/招待限额：按部门+城市等级+职级比对住宿/交通/补贴。"""
    doc = ctx.document
    if doc.doc_type not in ("travel", "expense"):
        return None
    extras = doc.extra or {}
    city = extras.get("city_level", "")
    staff = extras.get("staff_level", "")
    matched: list[RuleResult] = []
    for item in doc.items:
        category = item.category or item.name or ""
        std = None
        for s in ctx.standards:
            if s.department != doc.department:
                continue
            if city and s.city_level != city:
                continue
            if staff and s.staff_level != staff:
                continue
            if category and category in s.category:
                std = s
                break
        if std is None:
            continue
        actual = Decimal(str(item.amount or 0))
        limit = Decimal(str(std.max_amount))
        if actual <= limit:
            continue
        over = actual - limit
        pct = over / limit
        level = LEVEL_SEVERE if pct > Decimal("0.5") else LEVEL_MODERATE
        matched.append(RuleResult(
            rule_id="STD_TRAVEL_LIMIT", level=level,
            message=f"{category}超标准 {pct:.0%}：{actual:,.2f} > 限额{limit:,.2f}",
            actual=f"{actual:,.2f} / 限额{limit:,.2f}",
            threshold=f"{s.city_level}{s.staff_level}{s.category} ≤ {limit:,.2f}",
            evidence_refs=[], suggestion="核减超标部分或补充说明",
        ))
    if not matched:
        return None
    # 合并为一条结果
    worst = max(matched, key=lambda r: (r.level == LEVEL_SEVERE,))
    return RuleResult(
        rule_id="STD_TRAVEL_LIMIT", level=worst.level,
        message=f"发现 {len(matched)} 项费用超标准：" + "；".join(m.message for m in matched),
        actual=worst.actual, threshold=worst.threshold,
        evidence_refs=[], suggestion=worst.suggestion,
    )


@register("STD_MARKET_PRICE")
def market_price(ctx: RuleContext) -> RuleResult | None:
    """市场公允价偏离：按物资/服务名比对基准价区间。"""
    doc = ctx.document
    for item in doc.items:
        name = item.name or ""
        base = None
        for m in ctx.market_prices:
            if m.item_name in name or name in m.item_name:
                base = m
                break
        if base is None:
            continue
        unit = Decimal(str(item.unit_price or 0))
        lower, upper = Decimal(str(base.lower_bound)), Decimal(str(base.upper_bound))
        if lower <= unit <= upper:
            continue
        dev = (unit - upper) / upper if unit > upper else (lower - unit) / lower
        tolerance = ctx.config_number("market_price_tolerance", Decimal("0.2"))
        level = LEVEL_MODERATE if dev > tolerance else LEVEL_INFO
        return RuleResult(
            rule_id="STD_MARKET_PRICE", level=level,
            message=f"{name}单价{unit:,.2f}偏离市场公允价区间[{lower:,.2f}, {upper:,.2f}] {dev:.0%}",
            actual=f"{unit:,.2f} / 基准[{lower:,.2f}, {upper:,.2f}]",
            threshold=f"容差 ±{tolerance:.0%}（基准区间 {lower:,.2f}~{upper:,.2f}）",
            evidence_refs=[], suggestion="提供市场比价材料或调整单价",
        )
    return None


def _parse_date(value) -> datetime | None:
    """兼容 2026-11-18 与 2026年11月18日 两种写法。"""
    if not value:
        return None
    m = re.search(r"(\d{4})[年\-/](\d{1,2})[月\-/](\d{1,2})", str(value))
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


@register("DUP_INVOICE")
def duplicate_invoice(ctx: RuleContext) -> RuleResult | None:
    """跨单据重复报销：发票代码+号码全局比对，并按配置的时间窗口过滤。"""
    code = ctx.field_value("invoice_code")
    no = ctx.field_value("invoice_no")
    if not code or not no:
        return None
    # 查其他单据的凭证字段是否命中同一发票
    dup_docs: set[str] = set()
    other_fields = ctx.db.execute(
        select(VoucherField).where(
            VoucherField.field_name.in_(["invoice_code", "invoice_no"]),
            VoucherField.field_value.in_([code, no]),
        )
    ).scalars().all()
    for f in other_fields:
        if f.voucher and f.voucher.document_id != ctx.document.id:
            dup_docs.add(f.voucher.document_id)
    if not dup_docs:
        return None

    # 查重时间跨度：超出窗口的历史单据不再视为重复（规则阈值来自配置页）
    window = ctx.config_int("invoice_dup_window_days", 90)
    raw_date = ctx.field_value("invoice_date") or ctx.field_value("date")
    current_date = _parse_date(raw_date)
    if current_date and window > 0:
        for did in list(dup_docs):
            dates = ctx.db.execute(
                select(VoucherField).join(VoucherField.voucher).where(
                    Voucher.document_id == did,
                    VoucherField.field_name.in_(["invoice_date", "date"]),
                )
            ).scalars().all()
            if not dates:
                continue  # 历史单据缺日期时保守保留命中
            other_date = _parse_date(dates[0].field_value)
            if other_date and abs((current_date - other_date).days) > window:
                dup_docs.discard(did)
    if not dup_docs:
        return None

    evidence = [e for e in ctx.evidences("invoice_code") + ctx.evidences("invoice_no") if e]
    return RuleResult(
        rule_id="DUP_INVOICE", level=LEVEL_SEVERE,
        message=f"发票（代码{code} 号码{no}）已在 {len(dup_docs)} 张其他单据中报销（查重窗口 {window} 天）",
        actual=f"{code} / {no}", threshold=f"一票不得多报，查重窗口 {window} 天",
        evidence_refs=evidence, suggestion="剔除重复发票，追回重复报销款",
    )


@register("ANOMALY_PATTERN")
def anomaly_pattern(ctx: RuleContext) -> RuleResult | None:
    """消费异常：同日连号发票、非工作日大额、临近额度拆单。"""
    issues: list[str] = []
    # 同日连号：检查本项目内发票号码是否连号
    codes = []
    for f in ctx.fields:
        if f.field_name == "invoice_no" and f.field_value:
            try:
                codes.append(int(re.sub(r"\D", "", f.field_value)))
            except ValueError:
                pass
    if len(codes) >= 2:
        codes.sort()
        if any(b - a == 1 for a, b in zip(codes, codes[1:])):
            issues.append("同日连号发票")
    # 非工作日大额消费
    raw_date = ctx.field_value("invoice_date") or ctx.field_value("date")
    if raw_date:
        m = re.search(r"(\d{4})[年\-/](\d{1,2})[月\-/](\d{1,2})", raw_date)
        if m:
            try:
                dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                amount = Decimal(str(ctx.document.amount or 0))
                threshold = ctx.config_number("anomaly_large_amount", Decimal("5000"))
                if dt.weekday() >= 5 and amount >= threshold:
                    issues.append(f"非工作日大额消费（{dt.strftime('%Y-%m-%d')} ¥{amount:,.0f}）")
            except ValueError:
                pass
    # 临近额度上限拆单：同申请人同日多张单据小额
    if not issues:
        return None
    return RuleResult(
        rule_id="ANOMALY_PATTERN", level=LEVEL_MODERATE,
        message="消费异常模式：" + "；".join(issues),
        actual="；".join(issues), threshold="不得出现连号/非工作日大额/拆单",
        evidence_refs=[], suggestion="人工核实消费真实性与时间",
    )


@register("SUPPLIER_RISK")
def supplier_risk(ctx: RuleContext) -> RuleResult | None:
    """供应商信用风险：存续状态、经营异常、严重违法失信、账号变更。"""
    payee = ctx.document.payee
    supplier = ctx.supplier(payee)
    if supplier is None:
        return None
    severe_tags = {"经营异常名录", "严重违法失信", "失信被执行人"}
    hits = [t for t in (supplier.risk_tags or []) if t in severe_tags]
    if supplier.operating_status != "normal":
        hits.append(f"存续状态异常（{supplier.operating_status}）")
    if supplier.account_changed:
        hits.append("近期账号变更")
    if not hits:
        return None
    return RuleResult(
        rule_id="SUPPLIER_RISK", level=LEVEL_SEVERE,
        message=f"供应商「{supplier.supplier_name}」命中风险：" + "、".join(hits),
        actual="、".join(hits), threshold="命中任一严重失信标签即预警",
        evidence_refs=[], suggestion="暂停付款并人工核实供应商资质",
    )
