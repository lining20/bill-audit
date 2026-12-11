"""单据生命周期 API。"""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.schemas.document import (
    DocumentCreate,
    DocumentItemCreate,
    DocumentItemUpdate,
    DocumentListOut,
    DocumentOut,
    DocumentUpdate,
    StatusAction,
)
from app.services import document_service as svc

router = APIRouter(prefix="/documents", tags=["documents"])


def _get_or_404(db: Session, doc_id: str):
    doc = svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    return doc


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def create_document(
    payload: DocumentCreate,
    actor: str = Query("system"),
    db: Session = Depends(get_db),
):
    return svc.create_document(db, payload, actor)


@router.get("", response_model=DocumentListOut)
def list_documents(
    doc_no: str | None = None,
    doc_type: str | None = None,
    department: str | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    risk_level: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    total, docs = svc.list_documents(
        db,
        doc_no=doc_no,
        doc_type=doc_type,
        department=department,
        min_amount=min_amount,
        max_amount=max_amount,
        risk_level=risk_level,
        status=status_filter,
        page=page,
        page_size=page_size,
    )
    return DocumentListOut(total=total, page=page, page_size=page_size, items=docs)


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: str, db: Session = Depends(get_db)):
    return _get_or_404(db, doc_id)


@router.put("/{doc_id}", response_model=DocumentOut)
def update_document(
    doc_id: str,
    payload: DocumentUpdate,
    actor: str = Query("system"),
    db: Session = Depends(get_db),
):
    doc = _get_or_404(db, doc_id)
    try:
        return svc.update_document(db, doc, payload, actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{doc_id}/items", response_model=DocumentOut)
def add_item(doc_id: str, payload: DocumentItemCreate, db: Session = Depends(get_db)):
    doc = _get_or_404(db, doc_id)
    try:
        return svc.add_item(db, doc, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{doc_id}/items/{item_id}", response_model=DocumentOut)
def update_item(
    doc_id: str, item_id: str, payload: DocumentItemUpdate, db: Session = Depends(get_db)
):
    doc = _get_or_404(db, doc_id)
    try:
        return svc.update_item(db, doc, item_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/{doc_id}/items/{item_id}", response_model=DocumentOut)
def remove_item(doc_id: str, item_id: str, db: Session = Depends(get_db)):
    doc = _get_or_404(db, doc_id)
    try:
        return svc.remove_item(db, doc, item_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{doc_id}/actions", response_model=DocumentOut)
def change_status(doc_id: str, payload: StatusAction, db: Session = Depends(get_db)):
    doc = _get_or_404(db, doc_id)
    try:
        return svc.change_status(db, doc, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
