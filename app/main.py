"""FastAPI 应用入口。"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.config import router as config_router
from app.api.dashboard import router as dashboard_router
from app.api.document_enhance import router as document_enhance_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.reports import router as reports_router
from app.api.reviews import router as reviews_router
from app.api.rules import router as rules_router
from app.api.vouchers import router as vouchers_router
from app.db.base import Base, SessionLocal, engine
from app.services.config_service import ensure_default_configs


@asynccontextmanager
async def lifespan(app: FastAPI):
    # S7：启动时确保配置表存在并补齐默认阈值，避免新环境缺表导致规则读不到配置
    import app.db.models  # noqa: F401 - 触发模型注册
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        ensure_default_configs(db)
    yield


app = FastAPI(title="财务单据智能风险审核系统", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
# 增强路由先注册，避免 /documents/{doc_id} 抢占 batch-import 等静态路径
app.include_router(document_enhance_router)
app.include_router(documents_router)
app.include_router(vouchers_router)
app.include_router(rules_router)
app.include_router(reviews_router)
app.include_router(reports_router)
app.include_router(dashboard_router)
app.include_router(config_router)


@app.get("/")
def root() -> dict:
    return {
        "name": "财务单据智能风险审核系统",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health",
    }
