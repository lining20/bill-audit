"""人工复核、风险项标记与审批流转的 API 数据契约。"""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RuleStatusUpdate(BaseModel):
    """标记单条风险项的复核状态。"""
    status: str  # pending / confirmed / ignored
    actor: str = "finance-reviewer"
    comment: str | None = None


class ReviewCreate(BaseModel):
    """提交复核批注或审批动作。"""
    action: str  # comment / approve / return / reject
    actor: str = "finance-reviewer"
    comment: str | None = None


class ReviewOut(BaseModel):
    id: str
    document_id: str
    reviewer: str
    action: str
    comment: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditOut(BaseModel):
    id: str
    actor: str
    action: str
    target_type: str
    target_id: str
    detail: dict[str, Any] = Field(default_factory=dict)
    rule_version: str | None = None
    snapshot_fingerprint: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DecisionOut(BaseModel):
    """审批动作执行结果。"""
    document_id: str
    doc_no: str
    status: str
    risk_level: str
    snapshot_fingerprint: str | None = None
    review_id: str
    message: str


class WorkbenchOut(BaseModel):
    """工作台一屏所需的完整数据：单据 + 规则 + 凭证 + 复核 + 审计。"""
    document: dict[str, Any]
    rules: list[dict[str, Any]] = Field(default_factory=list)
    vouchers: list[dict[str, Any]] = Field(default_factory=list)
    reviews: list[dict[str, Any]] = Field(default_factory=list)
    audit: list[dict[str, Any]] = Field(default_factory=list)
