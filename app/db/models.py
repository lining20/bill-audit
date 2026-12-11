"""核心数据模型：单据生命周期、凭证锚点、规则结果、复核与审计。"""
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class TimestampMixin:
    created_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class Document(Base, TimestampMixin):
    """单据主表，五类单据共用，类型特有字段放 extra。"""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    doc_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    doc_type: Mapped[str] = mapped_column(String(32), index=True)
    applicant: Mapped[str] = mapped_column(String(64))
    department: Mapped[str] = mapped_column(String(64), index=True)
    payee: Mapped[str] = mapped_column(String(128))
    amount: Mapped[Any] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(8), default="CNY")
    subject: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    risk_level: Mapped[str] = mapped_column(String(16), default="none", index=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    snapshot_fingerprint: Mapped[str | None] = mapped_column(String(64))
    submitted_at: Mapped[Any] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list["DocumentItem"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    vouchers: Mapped[list["Voucher"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    rule_results: Mapped[list["RuleResult"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    reviews: Mapped[list["Review"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentItem(Base):
    """单据支出明细。"""

    __tablename__ = "document_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    spec: Mapped[str | None] = mapped_column(String(128))
    quantity: Mapped[Any] = mapped_column(Numeric(18, 4), default=1)
    unit_price: Mapped[Any] = mapped_column(Numeric(18, 2), default=0)
    amount: Mapped[Any] = mapped_column(Numeric(18, 2))
    category: Mapped[str | None] = mapped_column(String(64))

    document: Mapped["Document"] = relationship(back_populates="items")


class Voucher(Base, TimestampMixin):
    """上传的凭证原件。"""

    __tablename__ = "vouchers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), index=True
    )
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(32))
    mime_type: Mapped[str] = mapped_column(String(64))
    page_count: Mapped[int] = mapped_column(default=1)
    storage_path: Mapped[str] = mapped_column(Text)
    parse_status: Mapped[str] = mapped_column(String(16), default="pending", index=True)

    document: Mapped["Document"] = relationship(back_populates="vouchers")
    fields: Mapped[list["VoucherField"]] = relationship(
        back_populates="voucher", cascade="all, delete-orphan"
    )


class VoucherField(Base):
    """凭证抽取字段，带归一化坐标锚点与置信度。"""

    __tablename__ = "voucher_fields"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    voucher_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("vouchers.id"), index=True
    )
    field_name: Mapped[str] = mapped_column(String(64), index=True)
    field_value: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Any] = mapped_column(Numeric(5, 4))
    page: Mapped[int] = mapped_column(default=1)
    bbox_x1: Mapped[Any] = mapped_column(Numeric(10, 4))
    bbox_y1: Mapped[Any] = mapped_column(Numeric(10, 4))
    bbox_x2: Mapped[Any] = mapped_column(Numeric(10, 4))
    bbox_y2: Mapped[Any] = mapped_column(Numeric(10, 4))
    raw_text: Mapped[str | None] = mapped_column(Text)

    voucher: Mapped["Voucher"] = relationship(back_populates="fields")


class RuleResult(Base, TimestampMixin):
    """规则命中结果，evidence_refs 指向 VoucherField.id。"""

    __tablename__ = "rule_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), index=True
    )
    rule_id: Mapped[str] = mapped_column(String(64), index=True)
    level: Mapped[str] = mapped_column(String(16), index=True)
    message: Mapped[str] = mapped_column(Text)
    actual: Mapped[str | None] = mapped_column(Text)
    threshold: Mapped[str | None] = mapped_column(Text)
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    suggestion: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)

    document: Mapped["Document"] = relationship(back_populates="rule_results")


class Review(Base, TimestampMixin):
    """人工复核与审批动作。"""

    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), index=True
    )
    reviewer: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))
    comment: Mapped[str | None] = mapped_column(Text)

    document: Mapped["Document"] = relationship(back_populates="reviews")


class AuditLog(Base):
    """全链路审计轨迹。"""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(36), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    rule_version: Mapped[str | None] = mapped_column(String(32))
    snapshot_fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class StandardLimit(Base, TimestampMixin):
    """差旅与招待费用标准。"""

    __tablename__ = "standard_limits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    department: Mapped[str] = mapped_column(String(64), index=True)
    city_level: Mapped[str] = mapped_column(String(32))
    staff_level: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(32))
    max_amount: Mapped[Any] = mapped_column(Numeric(18, 2))
    daily_allowance: Mapped[Any] = mapped_column(Numeric(18, 2), default=0)


class MarketPrice(Base, TimestampMixin):
    """市场公允价基准区间。"""

    __tablename__ = "market_prices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    item_name: Mapped[str] = mapped_column(String(128), index=True)
    spec: Mapped[str | None] = mapped_column(String(128))
    lower_bound: Mapped[Any] = mapped_column(Numeric(18, 2))
    upper_bound: Mapped[Any] = mapped_column(Numeric(18, 2))


class SupplierRisk(Base, TimestampMixin):
    """供应商风险名录：存续状态、经营异常、失信记录、账号变更。"""

    __tablename__ = "supplier_risks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    operating_status: Mapped[str] = mapped_column(String(32), default="normal")
    risk_tags: Mapped[list] = mapped_column(JSON, default=list)
    account_changed: Mapped[bool] = mapped_column(default=False)


class RuleConfig(Base, TimestampMixin):
    """规则阈值与审批流配置：可视化维护，规则引擎运行时读取。"""

    __tablename__ = "rule_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    config_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    config_value: Mapped[str] = mapped_column(Text)
    value_type: Mapped[str] = mapped_column(String(16), default="number")
    label: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)


class DocumentSnapshot(Base):
    """单据版本快照（P1-03）：每次建单/编辑/提交留一份完整内容，用于 diff 对比。"""

    __tablename__ = "document_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    version: Mapped[int] = mapped_column(default=1)
    action: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(64), default="system")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class ReportArchive(Base):
    """不可变审查归档记录。"""

    __tablename__ = "report_archives"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), unique=True, index=True
    )
    report_no: Mapped[str] = mapped_column(String(64), unique=True)
    pdf_path: Mapped[str | None] = mapped_column(Text)
    excel_path: Mapped[str | None] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64))
    generated_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
