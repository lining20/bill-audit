"""台账增强 API：批量导入单据（P1-02）、单据版本快照 diff（P1-03）。"""
import csv
import io
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.schemas.document import DocumentCreate, DocumentItemCreate, DocumentOut
from app.services import document_service as doc_svc
from app.services import snapshot_service as snap_svc

router = APIRouter(prefix="/documents", tags=["documents-enhance"])

CSV_COLUMNS = ["doc_type", "applicant", "department", "payee",
               "amount", "currency", "subject", "item_name", "item_amount"]


class BatchImportIn(BaseModel):
    """支持 CSV 文本或 JSON 数组两种输入。"""
    csv: str | None = None
    documents: list[dict] | None = None
    actor: str = "batch-importer"


class BatchImportOut(BaseModel):
    total: int
    created: int
    failed: int
    created_docs: list[dict]
    errors: list[dict]


def _row_to_payload(row: dict) -> DocumentCreate:
    def dec(value, default="0"):
        try:
            return Decimal(str(value or default))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"金额格式不合法: {value!r}") from exc

    payload = DocumentCreate(
        doc_type=str(row.get("doc_type") or "expense").strip(),
        applicant=str(row.get("applicant") or "").strip(),
        department=str(row.get("department") or "").strip(),
        payee=str(row.get("payee") or "").strip(),
        amount=dec(row.get("amount")),
        currency=str(row.get("currency") or "CNY").strip(),
        subject=str(row.get("subject") or "").strip() or None,
        items=[],
    )
    for field in ("doc_type", "applicant", "department", "payee"):
        if not getattr(payload, field):
            raise ValueError(f"缺少必填字段 {field}")
    if payload.doc_type not in doc_svc.DOC_PREFIX:
        raise ValueError(f"未知单据类型 {payload.doc_type}，可选: {', '.join(doc_svc.DOC_PREFIX)}")

    items = row.get("items")
    if items is None:
        name = str(row.get("item_name") or "").strip()
        if name:
            items = [{"name": name, "amount": row.get("item_amount") or row.get("amount")}]
    if items:
        payload.items = [
            DocumentItemCreate(
                name=str(i.get("name") or "").strip(),
                amount=dec(i.get("amount")),
                quantity=dec(i.get("quantity"), "1"),
                unit_price=dec(i.get("unit_price"), "0"),
                spec=i.get("spec"), category=i.get("category"),
            )
            for i in items
        ]
    return payload


def _parse_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    if reader.fieldnames is None:
        raise ValueError("CSV 缺少表头")
    missing = [c for c in CSV_COLUMNS[:5] if c not in reader.fieldnames]
    if missing:
        raise ValueError(f"CSV 缺少列: {', '.join(missing)}")
    return [dict(row) for row in reader]


@router.post("/batch-import", response_model=BatchImportOut)
def batch_import(payload: BatchImportIn, db: Session = Depends(get_db)):
    """逐行导入，单行失败不影响其他行；导入结果均为草稿。"""
    if payload.csv:
        try:
            rows = _parse_csv(payload.csv)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif payload.documents is not None:
        rows = payload.documents
    else:
        raise HTTPException(status_code=400, detail="请提供 csv 或 documents")

    created_docs: list[dict] = []
    errors: list[dict] = []
    for index, row in enumerate(rows, start=1):
        try:
            doc = doc_svc.create_document(db, _row_to_payload(row), payload.actor)
            created_docs.append({"id": doc.id, "doc_no": doc.doc_no,
                                 "amount": float(doc.amount)})
        except (ValueError, TypeError, KeyError) as exc:
            # 单行失败：回滚该行未提交的变更，继续处理下一行
            db.rollback()
            errors.append({"row": index, "error": str(exc), "data": row})
    return BatchImportOut(
        total=len(rows), created=len(created_docs), failed=len(errors),
        created_docs=created_docs, errors=errors,
    )


@router.get("/{doc_id}/snapshots", response_model=list[dict])
def list_snapshots(doc_id: str, db: Session = Depends(get_db)):
    if doc_svc.get_document(db, doc_id) is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    return snap_svc.list_snapshots(db, doc_id)


@router.get("/{doc_id}/diff", response_model=dict)
def diff_snapshots(doc_id: str, from_version: int, to_version: int,
                   db: Session = Depends(get_db)):
    if doc_svc.get_document(db, doc_id) is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    try:
        return snap_svc.diff(db, doc_id, from_version, to_version)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
