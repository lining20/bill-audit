"""凭证解析、字段锚点与以图生单预填的 API 数据契约。"""
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class AnchorOut(BaseModel):
    """单个字段的证据锚点，bbox 为 0-1 归一化坐标。"""

    field_name: str
    field_value: str
    confidence: float
    page: int = 1
    bbox: list[float] | None = None
    raw_text: str | None = None
    id: str | None = None


class VoucherOut(BaseModel):
    id: str
    document_id: str
    file_name: str
    file_type: str
    mime_type: str
    page_count: int
    parse_status: str
    fields: list[AnchorOut] = Field(default_factory=list)
    created_at: Any = None
    model_config = ConfigDict(from_attributes=True)


class VoucherListOut(BaseModel):
    total: int
    items: list[VoucherOut]


class DocumentTypeSuggestion(BaseModel):
    doc_type: str
    label: str
    confidence: float


class PrefillField(BaseModel):
    """以图生单预填的单个字段，low_confidence 标记需人工重点核对。"""

    field: str
    label: str
    value: Any
    confidence: float
    low_confidence: bool
    needs_review: bool = False


class PrefillResult(BaseModel):
    """图片预填结果，字段值可直接灌入新建单据表单。"""

    success: bool
    source: str = "model"
    doc_type: DocumentTypeSuggestion | None = None
    fields: list[PrefillField] = Field(default_factory=list)
    items: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    raw_text: str | None = None
    message: str | None = None

    @field_serializer("fields", when_used="json")
    def serialize_fields(self, value: list[PrefillField]) -> list[dict]:
        return [f.model_dump() for f in value]


class ParseResult(BaseModel):
    """一次解析的完整结果。"""

    voucher_id: str
    parse_status: str
    field_count: int
    fields: list[AnchorOut] = Field(default_factory=list)
    source: str = "model"
    warnings: list[str] = Field(default_factory=list)
