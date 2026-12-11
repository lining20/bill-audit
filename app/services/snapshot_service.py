"""单据版本快照服务（P1-03）：留痕、列表与字段级 diff。

快照只在建单 / 编辑 / 提交 / 重新提交时生成，避免与 S5 的归档指纹、
S6 的审计轨迹混在一起。payload 为纯 JSON，便于版本间逐字段比较。
"""
import hashlib
import json
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentSnapshot

SNAPSHOT_FIELDS = (
    "doc_no", "doc_type", "applicant", "department", "payee",
    "amount", "currency", "subject", "status", "risk_level", "extra",
)
FIELD_LABELS = {
    "doc_no": "单据编号", "doc_type": "单据类型", "applicant": "申请人",
    "department": "所属部门", "payee": "收款方", "amount": "申报金额",
    "currency": "币种", "subject": "事由", "status": "状态",
    "risk_level": "风险等级", "extra": "扩展信息", "items": "费用明细",
}


def _serialize(doc: Document) -> dict:
    payload = {}
    for field in SNAPSHOT_FIELDS:
        value = getattr(doc, field, None)
        if isinstance(value, Decimal):
            value = float(value)
        payload[field] = value
    payload["items"] = [
        {
            "name": i.name, "spec": i.spec, "quantity": float(i.quantity or 0),
            "unit_price": float(i.unit_price or 0), "amount": float(i.amount or 0),
            "category": i.category,
        }
        for i in doc.items
    ]
    return payload


def capture(db: Session, doc: Document, action: str,
            actor: str = "system", commit: bool = False) -> DocumentSnapshot:
    """生成一版快照；version 按单据自增。"""
    payload = _serialize(doc)
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    max_version = db.scalar(
        select(func.coalesce(func.max(DocumentSnapshot.version), 0))
        .where(DocumentSnapshot.document_id == doc.id)
    ) or 0
    # 同一事务内可能连续留痕（如建单后立刻提交），把尚未 flush 的快照也算进去
    pending = sum(
        1 for obj in db.new
        if isinstance(obj, DocumentSnapshot) and obj.document_id == doc.id
    )
    version = max_version + pending + 1
    snap = DocumentSnapshot(
        id=str(uuid.uuid4()), document_id=doc.id, version=version,
        action=action, actor=actor, payload=payload,
        fingerprint=hashlib.sha256(blob.encode("utf-8")).hexdigest(),
    )
    db.add(snap)
    if commit:
        db.commit()
    return snap


def list_snapshots(db: Session, doc_id: str) -> list[dict]:
    rows = db.scalars(
        select(DocumentSnapshot)
        .where(DocumentSnapshot.document_id == doc_id)
        .order_by(DocumentSnapshot.version)
    ).all()
    return [{
        "id": s.id, "version": s.version, "action": s.action,
        "actor": s.actor, "fingerprint": s.fingerprint,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "item_count": len(s.payload.get("items", [])),
        "amount": s.payload.get("amount"),
    } for s in rows]


def _diff_values(before, after, label):
    if before == after:
        return []
    return [{"field": label, "label": FIELD_LABELS.get(label, label),
             "before": before, "after": after, "kind": "changed"}]


def diff(db: Session, doc_id: str, from_version: int,
         to_version: int) -> dict:
    """对比两个版本，返回主表字段差异 + 明细行增删改。"""
    rows = db.scalars(
        select(DocumentSnapshot).where(
            DocumentSnapshot.document_id == doc_id,
            DocumentSnapshot.version.in_([from_version, to_version]),
        )
    ).all()
    by_version = {r.version: r for r in rows}
    if from_version not in by_version or to_version not in by_version:
        raise LookupError("快照版本不存在")
    left, right = by_version[from_version], by_version[to_version]

    changes = []
    for field in SNAPSHOT_FIELDS + ("items",):
        if field == "items":
            continue
        changes.extend(_diff_values(left.payload.get(field),
                                    right.payload.get(field), field))

    old_items = {i["name"]: i for i in left.payload.get("items", [])}
    new_items = {i["name"]: i for i in right.payload.get("items", [])}
    for name in sorted(set(old_items) | set(new_items)):
        if name not in old_items:
            changes.append({"field": "items", "label": f"明细新增：{name}",
                            "before": None, "after": new_items[name], "kind": "added"})
        elif name not in new_items:
            changes.append({"field": "items", "label": f"明细删除：{name}",
                            "before": old_items[name], "after": None, "kind": "removed"})
        elif old_items[name] != new_items[name]:
            changes.append({"field": "items", "label": f"明细变更：{name}",
                            "before": old_items[name], "after": new_items[name],
                            "kind": "changed"})

    return {
        "document_id": doc_id,
        "from": {"version": from_version, "action": left.action,
                 "actor": left.actor, "fingerprint": left.fingerprint},
        "to": {"version": to_version, "action": right.action,
               "actor": right.actor, "fingerprint": right.fingerprint},
        "changes": changes,
        "same_fingerprint": left.fingerprint == right.fingerprint,
    }
