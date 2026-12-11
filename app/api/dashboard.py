"""风控总览大盘 API：指标卡、风险排行、金额分布、待办任务。"""
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import AuditLog, Document, RuleResult, Voucher
from app.rules.engine import RULE_VERSION

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

TYPE_LABELS = {
    "payment": "对公付款单", "advance": "预付款单", "batch_payment": "批量付款单",
    "expense": "费用报销单", "travel": "差旅报销单",
}
RULE_LABELS = {
    "AMT_DOC_VS_INVOICE": "单据与发票核对",
    "AMT_ITEMS_VS_TOTAL": "明细与总额校验",
    "AMT_CONTRACT_PAYMENT": "合同付款核验",
    "AMT_BATCH_DEDUP": "批量付款防重",
    "STD_TRAVEL_LIMIT": "费用标准合规",
    "STD_MARKET_PRICE": "市场公允价偏离",
    "DUP_INVOICE": "重复报销排查",
    "ANOMALY_PATTERN": "消费异常模式",
    "SUPPLIER_RISK": "供应商信用风险",
    "DOC_VOUCHER_MISSING": "凭证缺失（金额未核对）",
}
LEVEL_LABELS = {"severe": "严重", "moderate": "中度", "info": "提示"}
AMOUNT_BUCKETS = [
    ("0-1万", 0, 10000), ("1-5万", 10000, 50000),
    ("5-20万", 50000, 200000), ("20-50万", 200000, 500000),
    ("50万以上", 500000, None),
]


def _money(value) -> float:
    return float(value or 0)


@router.get("/summary", response_model=dict)
def summary(db: Session = Depends(get_db)):
    """一次装配大盘所需的全部统计，数据量小，用 Python 聚合即可。"""
    docs = list(db.scalars(select(Document)).all())
    results = list(db.scalars(select(RuleResult)).all())

    pending = [d for d in docs if d.status in ("submitted", "reviewing")]
    high_risk = [d for d in docs if d.risk_level == "high"]
    total_amount = sum((Decimal(str(d.amount or 0)) for d in docs), Decimal("0"))

    # 拦截违规金额：命中严重规则且未审批通过的单据金额合计
    severe_doc_ids = {r.document_id for r in results if r.level == "severe"}
    intercepted = sum(
        (Decimal(str(d.amount or 0)) for d in docs
         if d.id in severe_doc_ids and d.status != "approved"),
        Decimal("0"),
    )

    # 风险等级分布
    risk_dist = [
        {"key": key, "label": label,
         "count": sum(1 for d in docs if d.risk_level == key)}
        for key, label in (("high", "高风险"), ("medium", "中风险"),
                           ("low", "低风险"), ("unverified", "未核对"),
                           ("none", "无风险"))
    ]

    # 高频风险类型排行（按命中次数倒序）
    counts: dict[str, dict] = {}
    for r in results:
        if r.rule_id == "DOC_VOUCHER_MISSING":
            continue  # 完整性标记，不算风险类型，避免污染排行
        item = counts.setdefault(r.rule_id, {
            "rule_id": r.rule_id,
            "label": RULE_LABELS.get(r.rule_id, r.rule_id),
            "level": r.level, "count": 0,
        })
        item["count"] += 1
        if r.level == "severe":
            item["level"] = "severe"
        elif r.level == "moderate" and item["level"] != "severe":
            item["level"] = "moderate"
    risk_ranking = sorted(counts.values(), key=lambda x: -x["count"])

    # 单据金额分布
    amount_dist = []
    for label, low, high in AMOUNT_BUCKETS:
        matched = [d for d in docs
                   if _money(d.amount) >= low
                   and (high is None or _money(d.amount) < high)]
        amount_dist.append({
            "label": label, "count": len(matched),
            "amount": sum(_money(d.amount) for d in matched),
        })

    # 待办任务：待审与复核中，按提交时间倒序
    todos = sorted(pending, key=lambda d: d.submitted_at or d.created_at, reverse=True)[:8]
    todo_list = [{
        "id": d.id, "doc_no": d.doc_no,
        "doc_type_label": TYPE_LABELS.get(d.doc_type, d.doc_type),
        "department": d.department, "applicant": d.applicant,
        "amount": _money(d.amount), "risk_level": d.risk_level,
        "status": d.status,
        "submitted_at": (d.submitted_at or d.created_at).isoformat()
        if (d.submitted_at or d.created_at) else None,
    } for d in todos]

    # 最近动态：补上单据编号，便于定位「这条操作是哪张单据的」
    recent = list(db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(8)
    ).all())

    def _doc_id_of(a: AuditLog) -> str | None:
        """从审计记录里反推单据 ID：凭证类事件把 doc_id 记在 detail 里。"""
        detail = a.detail or {}
        if isinstance(detail.get("doc_id"), str):
            return detail["doc_id"]
        if a.target_type in ("document", "voucher"):
            # 凭证事件在 S6 之后统一挂到单据维度，target_id 即单据 ID
            return a.target_id
        return None

    doc_ids = {did for did in (_doc_id_of(a) for a in recent) if did}
    doc_nos = dict(db.execute(
        select(Document.id, Document.doc_no).where(Document.id.in_(doc_ids))
    ).all()) if doc_ids else {}

    # 兜底：仍在按凭证 ID 记账的历史记录，通过凭证反查所属单据
    missing = doc_ids - set(doc_nos)
    voucher_to_doc = dict(db.execute(
        select(Voucher.id, Voucher.document_id).where(Voucher.id.in_(missing))
    ).all()) if missing else {}
    if voucher_to_doc:
        extra_nos = dict(db.execute(
            select(Document.id, Document.doc_no)
            .where(Document.id.in_(set(voucher_to_doc.values())))
        ).all())
        for vid, doc_id in voucher_to_doc.items():
            if doc_id in extra_nos:
                doc_nos[vid] = extra_nos[doc_id]

    activity = []
    for a in recent:
        did = _doc_id_of(a)
        known = did in doc_nos
        activity.append({
            "actor": a.actor, "action": a.action,
            "detail": a.detail,
            "target_type": a.target_type,
            "document_id": (voucher_to_doc.get(did) or did) if known else None,
            "doc_no": doc_nos[did] if known else None,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rule_version": RULE_VERSION,
        "metrics": {
            "pending_count": len(pending),
            "high_risk_count": len(high_risk),
            "total_amount": _money(total_amount),
            "intercepted_amount": _money(intercepted),
            "document_count": len(docs),
            "rule_hit_count": len(results),
        },
        "risk_distribution": risk_dist,
        "risk_ranking": risk_ranking,
        "amount_distribution": amount_dist,
        "todos": todo_list,
        "activity": activity,
    }
