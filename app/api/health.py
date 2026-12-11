"""健康检查：服务自身、数据库真实连通、配置脱敏。"""
from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app.config import settings
from app.db.base import engine

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health() -> dict:
    return {"status": "ok", "service": "bill-audit"}


@router.get("/db")
def health_db() -> dict:
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version()")).scalar_one()
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"database unavailable: {type(exc).__name__}"
        ) from exc
    return {
        "status": "ok",
        "database": "postgresql",
        "db_name": settings.postgres_db,
        "version": version,
    }


@router.get("/config")
def health_config() -> dict:
    return {"status": "ok", **settings.model_config_masked}
