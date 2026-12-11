"""单据与明细的 API 数据契约。"""
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class DocumentItemBase(BaseModel):
    name: str
    spec: str | None = None
    quantity: Decimal = Decimal("1")
    unit_price: Decimal = Decimal("0")
    amount: Decimal
    category: str | None = None

    @field_serializer("quantity", "unit_price", "amount", when_used="json")
    def decimal_to_float(self, value: Decimal) -> float:
        return float(value)


class DocumentItemCreate(DocumentItemBase):
    pass


class DocumentItemUpdate(BaseModel):
    name: str | None = None
    spec: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    category: str | None = None

    @field_serializer("quantity", "unit_price", "amount", when_used="json")
    def decimal_to_float(self, value: Decimal | None) -> float | None:
        return float(value) if value is not None else None


class DocumentItemOut(DocumentItemBase):
    id: str
    document_id: str
    model_config = ConfigDict(from_attributes=True)


class DocumentBase(BaseModel):
    doc_type: str
    applicant: str
    department: str
    payee: str
    amount: Decimal
    currency: str = "CNY"
    subject: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_serializer("amount", when_used="json")
    def decimal_to_float(self, value: Decimal) -> float:
        return float(value)


class DocumentCreate(DocumentBase):
    items: list[DocumentItemCreate] = Field(default_factory=list)


class DocumentUpdate(BaseModel):
    doc_type: str | None = None
    applicant: str | None = None
    department: str | None = None
    payee: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    subject: str | None = None
    extra: dict[str, Any] | None = None
    items: list[DocumentItemCreate] | None = None

    @field_serializer("amount", when_used="json")
    def decimal_to_float(self, value: Decimal | None) -> float | None:
        return float(value) if value is not None else None


class DocumentOut(DocumentBase):
    id: str
    doc_no: str
    status: str
    risk_level: str
    snapshot_fingerprint: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    items: list[DocumentItemOut] = Field(default_factory=list)
    model_config = ConfigDict(from_attributes=True)


class DocumentListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[DocumentOut]


class StatusAction(BaseModel):
    action: str
    actor: str = "system"
    comment: str | None = None
