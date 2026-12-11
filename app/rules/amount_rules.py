"""金额交叉核对规则：P0-10~P0-13。"""
from collections import defaultdict
from decimal import Decimal

from app.rules.engine import (
    LEVEL_INFO, LEVEL_MODERATE, LEVEL_SEVERE, RuleContext, RuleResult, register,
)


def _diff_ratio(actual: Decimal, expected: Decimal) -> Decimal:
    if expected == 0:
        return Decimal("999")
    return abs(actual - expected) / abs(expected)


@register("AMT_DOC_VS_INVOICE")
def doc_vs_invoice(ctx: RuleContext) -> RuleResult | None:
    """单据申报金额 vs 全部关联发票价税合计。

    一张报销单可能附多张发票/水单，需汇总所有 total_amount 再比对，
    否则只会命中第一张凭证，产生「申报 6800 vs 发票 200」这类误判。
    """
    totals = ctx.field_decimals("total_amount")
    if not totals:
        return None
    invoice = sum(totals, Decimal("0"))
    declared = Decimal(str(ctx.document.amount or 0))
    diff = declared - invoice
    ratio = _diff_ratio(declared, invoice)
    evidence = ctx.evidences("total_amount")
    if abs(diff) < Decimal("0.01"):
        return RuleResult(
            rule_id="AMT_DOC_VS_INVOICE", level=LEVEL_INFO,
            message="单据申报金额与发票价税合计一致",
            actual=f"{declared} vs {invoice}", threshold="偏离比例 <= 1%",
            evidence_refs=evidence, suggestion="无需处置",
        )
    level = LEVEL_MODERATE if ratio > Decimal("0.05") else LEVEL_INFO
    return RuleResult(
        rule_id="AMT_DOC_VS_INVOICE", level=level,
        message=f"单据与发票金额不一致，差额 {diff:,.2f}，偏离 {ratio:.1%}",
        actual=f"{declared} vs {invoice}", threshold="偏离比例 <= 1%",
        evidence_refs=evidence,
        suggestion="核对发票金额或调整申报金额",
    )


@register("AMT_ITEMS_VS_TOTAL")
def items_vs_total(ctx: RuleContext) -> RuleResult | None:
    """明细合计 vs 单据申报总额。"""
    items = ctx.document.items
    if not items:
        return None
    total = sum((Decimal(str(i.amount or 0)) for i in items), Decimal("0"))
    declared = Decimal(str(ctx.document.amount or 0))
    diff = declared - total
    if abs(diff) < Decimal("0.01"):
        return RuleResult(
            rule_id="AMT_ITEMS_VS_TOTAL", level=LEVEL_INFO,
            message="明细合计与单据总额一致",
            actual=f"{declared} vs {total}", threshold="差额 = 0",
            evidence_refs=[], suggestion="无需处置",
        )
    return RuleResult(
        rule_id="AMT_ITEMS_VS_TOTAL",
        level=LEVEL_MODERATE if abs(diff) >= Decimal("0.01") else LEVEL_INFO,
        message=f"明细合计与申报总额不符，差额 {diff:,.2f}",
        actual=f"{declared} vs {total}", threshold="差额 = 0",
        evidence_refs=[], suggestion="核对明细是否漏项或金额录入错误",
    )


@register("AMT_CONTRACT_PAYMENT")
def contract_payment(ctx: RuleContext) -> RuleResult | None:
    """合同付款比例 vs 申请金额。"""
    ratio_str = ctx.field_value("payment_ratio")
    contract_amount = ctx.field_decimal("contract_amount")
    if not ratio_str or contract_amount is None:
        return None
    try:
        pct = Decimal(ratio_str.replace("%", "").strip()) / Decimal("100")
    except Exception:  # noqa: BLE001
        return None
    payable = contract_amount * pct
    declared = Decimal(str(ctx.document.amount or 0))
    if declared <= payable:
        return RuleResult(
            rule_id="AMT_CONTRACT_PAYMENT", level=LEVEL_INFO,
            message="申请金额未超出合同约定阶段付款额",
            actual=f"{declared} / 应付{payable:,.2f}",
            threshold=f"合同{ctx.field_value('payment_stage') or '本阶段'}应付{payable:,.2f}",
            evidence_refs=[e for e in (ctx.evidence("payment_ratio"), ctx.evidence("contract_amount")) if e],
            suggestion="无需处置",
        )
    excess = declared - payable
    return RuleResult(
        rule_id="AMT_CONTRACT_PAYMENT", level=LEVEL_SEVERE,
        message=f"超前超额付款：合同约定本阶段应付{payable:,.2f}，实际申请{declared:,.2f}，超额{excess:,.2f}",
        actual=f"{declared:,.2f} / 应付{payable:,.2f}",
        threshold="不得超过合同阶段应付金额",
        evidence_refs=[e for e in (ctx.evidence("payment_ratio"), ctx.evidence("contract_amount")) if e],
        suggestion=f"核减至{payable:,.2f}或补充变更协议",
    )


@register("AMT_BATCH_DEDUP")
def batch_dedup(ctx: RuleContext) -> RuleResult | None:
    """批量付款防重：批次内重复收款账号/重复单笔金额。"""
    if ctx.document.doc_type != "batch_payment":
        return None
    accounts = defaultdict(int)
    amounts = defaultdict(int)
    for item in ctx.document.items:
        if item.spec:
            accounts[item.spec.strip()] += 1
        amounts[str(item.amount)] += 1
    dup_accounts = [k for k, v in accounts.items() if v > 1]
    dup_amounts = [k for k, v in amounts.items() if v > 1]
    if not dup_accounts and not dup_amounts:
        return None
    parts = []
    if dup_accounts:
        parts.append(f"重复收款账号：{', '.join(dup_accounts)}")
    if dup_amounts:
        parts.append(f"重复单笔金额：{', '.join(dup_amounts)}")
    return RuleResult(
        rule_id="AMT_BATCH_DEDUP", level=LEVEL_MODERATE,
        message="批量付款存在重复项：" + "；".join(parts),
        actual="；".join(parts), threshold="批次内收款账号与金额不得重复",
        evidence_refs=[], suggestion="核对批次明细，剔除重复付款",
    )
