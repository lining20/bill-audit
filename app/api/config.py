"""规则配置 API：阈值、审批流、三张配置库 CRUD 与配置变更审计（P1-04/P1-05）。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.services import config_service as svc

router = APIRouter(prefix="/config", tags=["config"])


class ConfigUpdateIn(BaseModel):
    config_value: str
    actor: str = "admin"


class CatalogIn(BaseModel):
    data: dict
    actor: str = "admin"


@router.get("/overview", response_model=dict)
def get_overview(db: Session = Depends(get_db)):
    """配置页首屏：阈值列表 + 三库条数 + 审批流节点。"""
    return svc.overview(db)


@router.get("/rules", response_model=list[dict])
def list_rules(db: Session = Depends(get_db)):
    return svc.list_configs(db)


@router.put("/rules/{key}", response_model=dict)
def update_rule(key: str, payload: ConfigUpdateIn, db: Session = Depends(get_db)):
    """修改阈值；规则引擎下次评估即读取新值，无需重启。"""
    try:
        return svc.update_config(db, key, payload.config_value, payload.actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/audit", response_model=list[dict])
def get_audit(limit: int = 50, db: Session = Depends(get_db)):
    return svc.list_audit(db, limit)


@router.get("/{kind}", response_model=list[dict])
def list_catalog(kind: str, db: Session = Depends(get_db)):
    _check_kind(kind)
    return svc.list_catalog(db, kind)


@router.post("/{kind}", response_model=dict, status_code=201)
def create_row(kind: str, payload: CatalogIn, db: Session = Depends(get_db)):
    _check_kind(kind)
    try:
        return svc.create_catalog_row(db, kind, payload.data, payload.actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{kind}/{row_id}", response_model=dict)
def update_row(kind: str, row_id: str, payload: CatalogIn,
               db: Session = Depends(get_db)):
    _check_kind(kind)
    try:
        return svc.update_catalog_row(db, kind, row_id, payload.data, payload.actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{kind}/{row_id}", response_model=dict)
def delete_row(kind: str, row_id: str, actor: str = "admin",
               db: Session = Depends(get_db)):
    _check_kind(kind)
    try:
        svc.delete_catalog_row(db, kind, row_id, actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": row_id}


def _check_kind(kind: str) -> None:
    if kind not in svc.CATALOG:
        raise HTTPException(status_code=404, detail="未知配置库")
