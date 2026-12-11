"""规则评估与结果查询 API。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.services import document_service as doc_svc
from app.services import rule_service as svc

router = APIRouter(prefix="/rules", tags=["rules"])


class EvaluateOut(BaseModel):
    document_id: str
    risk_level: str
    rule_version: str
    result_count: int
    results: list[dict]


class RuleResultOut(BaseModel):
    id: str
    rule_id: str
    level: str
    message: str
    actual: str | None = None
    threshold: str | None = None
    evidence_refs: list = []
    suggestion: str | None = None
    status: str

    model_config = {"from_attributes": True}


class ResultListOut(BaseModel):
    total: int
    items: list[RuleResultOut]


@router.post("/evaluate/{doc_id}", response_model=EvaluateOut)
def evaluate(doc_id: str, db: Session = Depends(get_db)):
    """对指定单据执行全部规则并落库结果。"""
    doc = doc_svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    return svc.evaluate_document(db, doc)


@router.get("/results/{doc_id}", response_model=ResultListOut)
def get_results(doc_id: str, db: Session = Depends(get_db)):
    """查询单据的规则命中结果。"""
    doc = doc_svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    results = svc.get_results(db, doc_id)
    return ResultListOut(total=len(results), items=results)
