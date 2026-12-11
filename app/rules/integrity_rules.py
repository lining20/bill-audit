"""资料完整性规则：凭证缺失时明确标记「金额未核对」，避免静默跳过被当成通过。

金额类规则（单据 vs 发票、合同阶段付款、重复发票、异常模式）都依赖凭证字段，
没有凭证时它们只会 return None —— 结果面板一片空白、评级却是 none/low，
在财务语义上「未核对」不等于「核对通过」，因此用一条 info 级规则把缺口显性化，
评级侧再把这种单据单独标为 unverified。
"""
from app.rules.engine import (
    LEVEL_INFO,
    RULE_VOUCHER_MISSING,
    RuleContext,
    RuleResult,
    register,
)


@register(RULE_VOUCHER_MISSING)
def voucher_missing(ctx: RuleContext) -> RuleResult | None:
    """无凭证、或有凭证但未识别出价税合计 → 金额无法交叉核对。"""
    if not ctx.vouchers:
        return RuleResult(
            rule_id=RULE_VOUCHER_MISSING,
            level=LEVEL_INFO,
            message="未附任何凭证，申报金额未与发票核对",
            actual="凭证 0 张",
            threshold="付款/报销类单据应附发票或合同",
            evidence_refs=[],
            suggestion="上传发票后重新评估；未核对不等同于无风险",
        )

    totals = ctx.field_decimals("total_amount")
    if not totals:
        return RuleResult(
            rule_id=RULE_VOUCHER_MISSING,
            level=LEVEL_INFO,
            message=f"已上传 {len(ctx.vouchers)} 张凭证，但未解析出价税合计，金额未核对",
            actual=f"凭证 {len(ctx.vouchers)} 张 / 有效金额字段 0 个",
            threshold="凭证需解析出价税合计（total_amount）",
            evidence_refs=ctx.evidences("total_amount"),
            suggestion="补传清晰凭证或手工补录发票金额后重新评估",
        )
    return None
