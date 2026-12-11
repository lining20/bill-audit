"""人工复核工作台 API：风险项标记、批注、审批流转、审计轨迹。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.schemas.document import StatusAction
from app.schemas.review import (
    AuditOut,
    DecisionOut,
    ReviewCreate,
    ReviewOut,
    RuleStatusUpdate,
    WorkbenchOut,
)
from app.services import document_service as doc_svc
from app.services import review_service as svc

router = APIRouter(prefix="/reviews", tags=["reviews"])


class RuleStatusOut(BaseModel):
    id: str
    document_id: str
    rule_id: str
    status: str

    model_config = ConfigDict(from_attributes=True)


def _get_doc_or_404(db: Session, doc_id: str):
    doc = doc_svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    return doc


@router.get("/{doc_id}/workbench", response_model=WorkbenchOut)
def get_workbench(doc_id: str, db: Session = Depends(get_db)):
    """一次拉齐工作台所需的单据、规则、凭证、复核与审计数据。"""
    doc = _get_doc_or_404(db, doc_id)
    return svc.workbench_data(db, doc)


@router.post("/rule-results/{result_id}/status", response_model=RuleStatusOut)
def mark_rule_status(
    result_id: str, payload: RuleStatusUpdate, db: Session = Depends(get_db)
):
    """标记风险项：待定 / 已确认 / 已忽略。"""
    try:
        return svc.mark_rule_status(db, result_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{doc_id}/comments", response_model=ReviewOut, status_code=201)
def add_comment(doc_id: str, payload: ReviewCreate, db: Session = Depends(get_db)):
    """录入人工复核批注。"""
    doc = _get_doc_or_404(db, doc_id)
    try:
        return svc.add_comment(db, doc, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{doc_id}/start-review", response_model=dict)
def start_review(doc_id: str, actor: str = "finance-reviewer", db: Session = Depends(get_db)):
    """将待审单据切换为复核中，明确当前处理人。"""
    doc = _get_doc_or_404(db, doc_id)
    try:
        updated = doc_svc.change_status(
            db, doc, StatusAction(action="start_review", actor=actor)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"document_id": updated.id, "status": updated.status, "actor": actor}


@router.post("/{doc_id}/decision", response_model=DecisionOut)
def decide(doc_id: str, payload: ReviewCreate, db: Session = Depends(get_db)):
    """终审动作：审批通过 / 退回补充材料 / 驳回。"""
    doc = _get_doc_or_404(db, doc_id)
    try:
        return svc.decide(db, doc, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{doc_id}/audit", response_model=list[AuditOut])
def get_audit(doc_id: str, db: Session = Depends(get_db)):
    """查询单据的全链路审计轨迹。"""
    _get_doc_or_404(db, doc_id)
    return svc.list_audit(db, doc_id)
