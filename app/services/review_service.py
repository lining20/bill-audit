"""人工复核服务：风险项标记、批注、审批流转、审计轨迹与归档快照。"""
import hashlib
import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog, Document, Review, RuleResult as RuleResultModel,
)
from app.rules.engine import RULE_VERSION
from app.schemas.document import StatusAction
from app.schemas.review import ReviewCreate, RuleStatusUpdate
from app.services import document_service as doc_svc

VALID_RULE_STATUSES = {"pending", "confirmed", "ignored"}
REVIEW_ACTIONS = {"approve", "return", "reject"}
ACTION_LABELS = {"approve": "审批通过", "return": "退回补充材料", "reject": "驳回"}


def _write_audit(
    db: Session,
    actor: str,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict | None = None,
    snapshot: str | None = None,
    rule_version: str | None = None,
) -> None:
    db.add(AuditLog(
        id=str(uuid.uuid4()),
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail or {},
        snapshot_fingerprint=snapshot,
        rule_version=rule_version,
    ))


def mark_rule_status(
    db: Session, result_id: str, payload: RuleStatusUpdate
) -> RuleResultModel:
    """标记单条风险项为待定/已确认/已忽略，并留痕。"""
    if payload.status not in VALID_RULE_STATUSES:
        raise ValueError(f"不支持的风险项状态: {payload.status}")
    result = db.get(RuleResultModel, result_id)
    if result is None:
        raise LookupError("风险项不存在")
    old_status = result.status
    result.status = payload.status
    db.add(Review(
        id=str(uuid.uuid4()),
        document_id=result.document_id,
        reviewer=payload.actor,
        action="rule_status",
        comment=payload.comment or f"风险项 {result.rule_id}: {old_status} → {payload.status}",
    ))
    # target 统一记为单据，保证工作台按单据查询审计轨迹时能聚合到这条动作
    _write_audit(
        db, payload.actor, "review.rule_status", "document", result.document_id,
        {"rule_id": result.rule_id, "rule_result_id": result.id,
         "from": old_status, "to": payload.status, "comment": payload.comment},
        rule_version=RULE_VERSION,
    )
    db.commit()
    db.refresh(result)
    return result


def add_comment(db: Session, doc: Document, payload: ReviewCreate) -> Review:
    """录入人工复核批注，不改变单据状态。"""
    comment = (payload.comment or "").strip()
    if not comment:
        raise ValueError("批注内容不能为空")
    review = Review(
        id=str(uuid.uuid4()),
        document_id=doc.id,
        reviewer=payload.actor,
        action="comment",
        comment=comment,
    )
    db.add(review)
    _write_audit(db, payload.actor, "review.comment", "document", doc.id,
                 {"comment": comment})
    db.commit()
    db.refresh(review)
    return review


def _snapshot_fingerprint(doc: Document) -> str:
    """对单据 + 规则结果 + 复核轨迹生成不可变归档指纹。"""
    rules = [
        {"rule_id": r.rule_id, "level": r.level, "message": r.message,
         "actual": r.actual, "threshold": r.threshold, "status": r.status}
        for r in doc.rule_results
    ]
    reviews = [
        {"reviewer": r.reviewer, "action": r.action, "comment": r.comment,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in doc.reviews
    ]
    payload = {
        "doc_no": doc.doc_no,
        "doc_type": doc.doc_type,
        "applicant": doc.applicant,
        "department": doc.department,
        "payee": doc.payee,
        "amount": str(doc.amount),
        "currency": doc.currency,
        "subject": doc.subject,
        "risk_level": doc.risk_level,
        "status": doc.status,
        "rule_version": RULE_VERSION,
        "rules": rules,
        "reviews": reviews,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def decide(db: Session, doc: Document, payload: ReviewCreate) -> dict:
    """执行审批流转：通过 / 退回补充材料 / 驳回。"""
    if payload.action not in REVIEW_ACTIONS:
        raise ValueError(f"不支持的审批动作: {payload.action}")
    if doc.status not in ("submitted", "reviewing"):
        raise ValueError(f"当前状态 {doc.status} 不允许审批")

    comment = (payload.comment or "").strip()
    if payload.action in ("return", "reject") and not comment:
        raise ValueError("退回或驳回必须填写审批意见")

    # 状态机守卫与状态变更复用 S1 的实现，保证单一入口
    old_status = doc.status
    doc_svc.change_status(
        db, doc,
        StatusAction(action=payload.action, actor=payload.actor, comment=comment),
    )

    review = Review(
        id=str(uuid.uuid4()),
        document_id=doc.id,
        reviewer=payload.actor,
        action=payload.action,
        comment=comment,
    )
    db.add(review)
    db.flush()  # 让快照能包含本次审批记录

    fingerprint = _snapshot_fingerprint(doc)
    doc.snapshot_fingerprint = fingerprint
    _write_audit(
        db, payload.actor, f"review.{payload.action}", "document", doc.id,
        {"from": old_status, "to": doc.status, "comment": comment,
         "risk_level": doc.risk_level},
        snapshot=fingerprint,
        rule_version=RULE_VERSION,
    )
    db.commit()
    db.refresh(doc)
    return {
        "document_id": doc.id,
        "doc_no": doc.doc_no,
        "status": doc.status,
        "risk_level": doc.risk_level,
        "snapshot_fingerprint": fingerprint,
        "review_id": review.id,
        "message": f"{ACTION_LABELS[payload.action]}成功",
    }


def list_reviews(db: Session, doc_id: str) -> list[Review]:
    return list(db.execute(
        select(Review).where(Review.document_id == doc_id).order_by(Review.created_at)
    ).scalars().all())


def list_audit(db: Session, doc_id: str, limit: int = 100) -> list[AuditLog]:
    return list(db.execute(
        select(AuditLog)
        .where(AuditLog.target_id == doc_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).scalars().all())


def workbench_data(db: Session, doc: Document) -> dict:
    """一次性装配工作台所需的全部数据，避免前端多次请求产生时序问题。"""
    from app.services.rule_service import get_results
    from app.services.voucher_service import anchor_to_dict, list_vouchers

    document = {
        "id": doc.id,
        "doc_no": doc.doc_no,
        "doc_type": doc.doc_type,
        "applicant": doc.applicant,
        "department": doc.department,
        "payee": doc.payee,
        "amount": float(doc.amount) if doc.amount is not None else 0,
        "currency": doc.currency,
        "subject": doc.subject,
        "status": doc.status,
        "risk_level": doc.risk_level,
        "snapshot_fingerprint": doc.snapshot_fingerprint,
        "submitted_at": doc.submitted_at.isoformat() if doc.submitted_at else None,
        "items": [
            {"id": i.id, "name": i.name, "spec": i.spec,
             "quantity": float(i.quantity) if i.quantity is not None else 0,
             "unit_price": float(i.unit_price) if i.unit_price is not None else 0,
             "amount": float(i.amount) if i.amount is not None else 0,
             "category": i.category}
            for i in doc.items
        ],
    }
    rules = [
        {"id": r.id, "rule_id": r.rule_id, "level": r.level, "message": r.message,
         "actual": r.actual, "threshold": r.threshold,
         "evidence_refs": r.evidence_refs or [], "suggestion": r.suggestion,
         "status": r.status}
        for r in get_results(db, doc.id)
    ]
    vouchers = [
        {"id": v.id, "file_name": v.file_name, "file_type": v.file_type,
         "page_count": v.page_count, "parse_status": v.parse_status,
         "fields": [anchor_to_dict(f) for f in v.fields]}
        for v in list_vouchers(db, doc.id)
    ]
    reviews = [
        {"id": r.id, "reviewer": r.reviewer, "action": r.action,
         "comment": r.comment,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in list_reviews(db, doc.id)
    ]
    audit = [
        {"id": a.id, "actor": a.actor, "action": a.action, "detail": a.detail,
         "rule_version": a.rule_version,
         "snapshot_fingerprint": a.snapshot_fingerprint,
         "created_at": a.created_at.isoformat() if a.created_at else None}
        for a in list_audit(db, doc.id)
    ]
    return {"document": document, "rules": rules, "vouchers": vouchers,
            "reviews": reviews, "audit": audit}
