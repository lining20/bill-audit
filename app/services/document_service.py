"""单据生命周期服务：编号生成、状态机、明细维护与审计留痕。"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, DocumentItem
from app.schemas.document import (
    DocumentCreate,
    DocumentItemCreate,
    DocumentItemUpdate,
    DocumentUpdate,
    StatusAction,
)
from app.services import snapshot_service as snap_svc

DOC_PREFIX = {
    "payment": "BK",
    "advance": "FK",
    "batch_payment": "PL",
    "expense": "BX",
    "travel": "CL",
}

ALLOWED_TRANSITIONS = {
    "submit": ({"draft"}, "submitted"),
    "withdraw": ({"submitted", "reviewing"}, "draft"),
    "void": ({"draft", "submitted", "reviewing", "returned"}, "void"),
    # S4 审批流转：提交后进入复核，可退回补充材料后重新提交，或终审通过/驳回
    "start_review": ({"submitted"}, "reviewing"),
    "approve": ({"submitted", "reviewing"}, "approved"),
    "return": ({"submitted", "reviewing"}, "returned"),
    "reject": ({"submitted", "reviewing"}, "rejected"),
    "resubmit": ({"returned"}, "submitted"),
}


def _write_audit(
    db: Session,
    actor: str,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            id=str(uuid.uuid4()),
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=detail or {},
        )
    )


def _new_doc_no(db: Session, doc_type: str) -> str:
    prefix = DOC_PREFIX.get(doc_type, "DG")
    year = datetime.now().year
    count = db.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.doc_type == doc_type)
    ) or 0
    return f"{prefix}-{year}-{count + 1:04d}"


def _item_to_model(item: DocumentItemCreate) -> DocumentItem:
    return DocumentItem(
        id=str(uuid.uuid4()),
        name=item.name,
        spec=item.spec,
        quantity=item.quantity,
        unit_price=item.unit_price,
        amount=item.amount,
        category=item.category,
    )


def create_document(db: Session, payload: DocumentCreate, actor: str = "system") -> Document:
    doc = Document(
        id=str(uuid.uuid4()),
        doc_no=_new_doc_no(db, payload.doc_type),
        doc_type=payload.doc_type,
        applicant=payload.applicant,
        department=payload.department,
        payee=payload.payee,
        amount=payload.amount,
        currency=payload.currency,
        subject=payload.subject,
        extra=payload.extra,
        status="draft",
        risk_level="none",
    )
    doc.items = [_item_to_model(item) for item in payload.items]
    db.add(doc)
    _write_audit(db, actor, "document.create", "document", doc.id, {"doc_no": doc.doc_no})
    snap_svc.capture(db, doc, "create", actor)
    db.commit()
    db.refresh(doc)
    return doc


def get_document(db: Session, doc_id: str) -> Document | None:
    return db.get(Document, doc_id)


def list_documents(
    db: Session,
    *,
    doc_no: str | None = None,
    doc_type: str | None = None,
    department: str | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    risk_level: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[int, list[Document]]:
    conditions = []
    if doc_no:
        conditions.append(Document.doc_no.ilike(f"%{doc_no}%"))
    if doc_type:
        conditions.append(Document.doc_type == doc_type)
    if department:
        conditions.append(Document.department == department)
    if min_amount is not None:
        conditions.append(Document.amount >= min_amount)
    if max_amount is not None:
        conditions.append(Document.amount <= max_amount)
    if risk_level:
        conditions.append(Document.risk_level == risk_level)
    if status:
        conditions.append(Document.status == status)

    total = db.scalar(
        select(func.count()).select_from(Document).where(*conditions)
    ) or 0
    docs = db.scalars(
        select(Document)
        .where(*conditions)
        .order_by(Document.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return total, list(docs)


def update_document(
    db: Session, doc: Document, payload: DocumentUpdate, actor: str = "system"
) -> Document:
    if doc.status != "draft":
        raise ValueError("只有草稿状态的单据可以编辑")
    for field in (
        "doc_type", "applicant", "department", "payee", "amount",
        "currency", "subject", "extra",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(doc, field, value)
    if payload.items is not None:
        doc.items.clear()
        doc.items = [_item_to_model(item) for item in payload.items]
    _write_audit(db, actor, "document.update", "document", doc.id, {"doc_no": doc.doc_no})
    snap_svc.capture(db, doc, "update", actor)
    db.commit()
    db.refresh(doc)
    return doc


def add_item(db: Session, doc: Document, item: DocumentItemCreate) -> Document:
    if doc.status != "draft":
        raise ValueError("只有草稿状态的单据可以维护明细")
    doc.items.append(_item_to_model(item))
    db.commit()
    db.refresh(doc)
    return doc


def update_item(
    db: Session, doc: Document, item_id: str, payload: DocumentItemUpdate
) -> Document:
    if doc.status != "draft":
        raise ValueError("只有草稿状态的单据可以维护明细")
    item = db.get(DocumentItem, item_id)
    if item is None or item.document_id != doc.id:
        raise LookupError("明细不存在")
    for field in ("name", "spec", "quantity", "unit_price", "amount", "category"):
        value = getattr(payload, field)
        if value is not None:
            setattr(item, field, value)
    db.commit()
    db.refresh(doc)
    return doc


def remove_item(db: Session, doc: Document, item_id: str) -> Document:
    if doc.status != "draft":
        raise ValueError("只有草稿状态的单据可以维护明细")
    item = db.get(DocumentItem, item_id)
    if item is None or item.document_id != doc.id:
        raise LookupError("明细不存在")
    doc.items.remove(item)
    db.commit()
    db.refresh(doc)
    return doc


def change_status(
    db: Session, doc: Document, payload: StatusAction
) -> Document:
    action = payload.action
    if action not in ALLOWED_TRANSITIONS:
        raise ValueError(f"不支持的动作: {action}")
    allowed, target = ALLOWED_TRANSITIONS[action]
    if doc.status not in allowed:
        raise ValueError(f"当前状态 {doc.status} 不允许执行 {action}")
    old_status = doc.status
    doc.status = target
    if action == "submit":
        doc.submitted_at = datetime.now(timezone.utc)
    _write_audit(
        db,
        payload.actor,
        f"document.{action}",
        "document",
        doc.id,
        {"from": old_status, "to": target, "comment": payload.comment},
    )
    if action in ("submit", "resubmit", "withdraw", "return", "reject", "approve"):
        snap_svc.capture(db, doc, action, payload.actor)
    db.commit()
    db.refresh(doc)
    return doc


def items_total(doc: Document) -> Decimal:
    return sum((item.amount for item in doc.items), Decimal("0"))
