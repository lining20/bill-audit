"""凭证服务：上传落盘、解析触发、字段落库、Fixture 降级加载。"""
import json
import logging
import shutil
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import AuditLog, Document, Voucher, VoucherField
from app.services.llm_adapter import (
    ExtractedField,
    ExtractionResult,
    extract_voucher_fields,
)

logger = logging.getLogger(__name__)

UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"
FIXTURE_DIR = Path(__file__).resolve().parent.parent.parent / "fixtures"
FIXTURE_PATH = FIXTURE_DIR / "scenario1.json"

ALLOWED_MIME = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
}
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20MB


def ensure_upload_dir() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def detect_file_type(mime: str, file_name: str) -> str | None:
    if mime in ALLOWED_MIME:
        return ALLOWED_MIME[mime]
    suffix = Path(file_name).suffix.lower().lstrip(".")
    return suffix if suffix in {"pdf", "png", "jpg", "jpeg"} else None


def _write_audit(
    db: Session, action: str, target_id: str, detail: dict,
    document_id: str | None = None,
) -> None:
    """审计统一按单据聚合（与 S4 复核动作一致），凭证 ID 保留在 detail。

    否则工作台/报告按 doc_id 查全链路轨迹时，会漏掉上传与解析这两段。
    """
    db.add(AuditLog(
        id=str(uuid.uuid4()), actor="system", action=action,
        target_type="voucher", target_id=document_id or target_id,
        detail={**detail, "voucher_id": target_id},
    ))


def save_upload(
    db: Session, doc: Document, *, file_name: str, mime_type: str,
    content: bytes, page_count: int = 1, actor: str = "system",
) -> Voucher:
    """保存上传文件为凭证记录。"""
    ensure_upload_dir()
    file_type = detect_file_type(mime_type, file_name)
    if file_type is None:
        raise ValueError(f"不支持的文件类型: {mime_type}")
    if len(content) > MAX_FILE_SIZE:
        raise ValueError("文件超过 20MB 限制")

    vid = str(uuid.uuid4())
    safe_name = f"{vid}.{file_type}"
    storage_path = UPLOAD_DIR / safe_name
    storage_path.write_bytes(content)

    voucher = Voucher(
        id=vid,
        document_id=doc.id,
        file_name=file_name,
        file_type=file_type,
        mime_type=mime_type,
        page_count=page_count,
        storage_path=str(storage_path),
        parse_status="pending",
    )
    db.add(voucher)
    _write_audit(db, "voucher.upload", vid,
                 {"doc_id": doc.id, "file_name": file_name, "actor": actor},
                 document_id=doc.id)
    db.commit()
    db.refresh(voucher)
    return voucher


def list_vouchers(db: Session, document_id: str) -> list[Voucher]:
    return list(db.scalars(
        select(Voucher).where(Voucher.document_id == document_id).order_by(Voucher.created_at)
    ).all())


def get_voucher(db: Session, voucher_id: str) -> Voucher | None:
    return db.get(Voucher, voucher_id)


def delete_voucher(db: Session, voucher: Voucher) -> None:
    """删除凭证记录与磁盘文件。"""
    path = Path(voucher.storage_path)
    vid = voucher.id
    doc_id = voucher.document_id
    file_name = voucher.file_name
    db.delete(voucher)
    _write_audit(db, "voucher.delete", vid, {"file_name": file_name},
                 document_id=doc_id)
    db.commit()
    if path.exists():
        try:
            path.unlink()
        except OSError as exc:
            logger.warning("failed to delete upload file %s: %s", path, exc)


def _persist_fields(db: Session, voucher: Voucher, fields: list[ExtractedField]) -> None:
    voucher.fields.clear()
    for f in fields:
        voucher.fields.append(VoucherField(
            id=str(uuid.uuid4()),
            field_name=f.field_name,
            field_value=f.field_value,
            confidence=f.confidence,
            page=f.page,
            bbox_x1=f.bbox[0] if f.bbox else None,
            bbox_y1=f.bbox[1] if f.bbox else None,
            bbox_x2=f.bbox[2] if f.bbox else None,
            bbox_y2=f.bbox[3] if f.bbox else None,
            raw_text=f.raw_text,
        ))


def parse_voucher(
    db: Session, voucher: Voucher, *, force_fixture: bool = False
) -> tuple[ExtractionResult, int]:
    """解析凭证并落库字段锚点，返回（抽取结果, 字段数）。

    force_fixture=True 时强制走预设字段，用于端到端演示回放，
    保证每次演示的字段值与坐标锚点完全一致，不受云 API 抖动影响。
    """
    path = Path(voucher.storage_path)
    if not path.exists():
        voucher.parse_status = "failed"
        db.commit()
        return ExtractionResult(source="error", warnings=["文件不存在"]), 0

    # Fixture 模式、PDF、合同类凭证走预设字段：合同条款文本密集，
    # 模板化抽取比多模态更稳定，且能保留精确的归一化坐标用于锚点高亮
    name = (voucher.file_name or "").lower()
    fixture_by_name = "合同" in name or "contract" in name
    if (force_fixture or settings.fixture_mode or voucher.file_type == "pdf"
            or fixture_by_name or not settings.studio_model_key):
        result = _load_fixture_fields(db, voucher)
    else:
        content = path.read_bytes()
        try:
            result = extract_voucher_fields(content, voucher.mime_type)
        except Exception as exc:  # noqa: BLE001
            logger.warning("parse failed for %s: %s", voucher.id, exc)
            result = _load_fixture_fields(db, voucher)
            result.warnings.append(f"云 API 解析失败，已降级 Fixture: {type(exc).__name__}")

    _persist_fields(db, voucher, result.fields)
    voucher.parse_status = "parsed" if result.fields else "failed"
    _write_audit(db, "voucher.parse", voucher.id, {
        "source": result.source,
        "field_count": len(result.fields),
        "warnings": result.warnings,
    }, document_id=voucher.document_id)
    db.commit()
    db.refresh(voucher)
    return result, len(result.fields)


def _fixture_index() -> dict[str, dict]:
    """按文件名（不含扩展名）索引所有场景 fixture 的凭证定义。

    支持 fixtures/scenario*.json 多场景，并纳入 prior_document 的历史凭证，
    用于重复发票等跨单据规则的演示数据。
    """
    index: dict[str, dict] = {}
    try:
        paths = sorted(FIXTURE_DIR.glob("scenario*.json"))
    except OSError:
        return index
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        defs = list(data.get("vouchers", []))
        prior = data.get("prior_document") or {}
        defs.extend(prior.get("vouchers", []))
        for v in defs:
            name = v.get("file_name")
            if name:
                index[Path(name).stem.lower()] = v
    return index


def _load_fixture_fields(db: Session, voucher: Voucher) -> ExtractionResult:
    """按文件名从场景 fixture 加载预设字段（坐标已是归一化 0-1）。

    优先按文件名精确匹配；未命中时回退到场景一的关键词规则，
    兼容用户现场上传的任意命名凭证。
    """
    chosen = _fixture_index().get(Path(voucher.file_name).stem.lower())
    if chosen is None:
        try:
            data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return ExtractionResult(source="fixture", warnings=[f"Fixture 读取失败: {exc}"])
        name = voucher.file_name.lower()
        if "合同" in name or "contract" in name:
            ref = "voucher-contract-001"
        elif "回单" in name or "bank" in name:
            ref = "voucher-bank-001"
        else:
            ref = "voucher-invoice-001"
        chosen = next((v for v in data.get("vouchers", []) if v.get("ref") == ref), None)
    if not chosen:
        return ExtractionResult(source="fixture", warnings=["Fixture 中无对应凭证数据"])

    fields = []
    for f in chosen.get("fields", []):
        fields.append(ExtractedField(
            field_name=f["field_name"],
            field_value=str(f["field_value"]),
            confidence=float(f.get("confidence", 0.9)),
            page=int(f.get("page", 1)),
            bbox=f.get("bbox"),
            raw_text=f.get("raw_text"),
        ))
    return ExtractionResult(
        fields=fields, source="fixture",
        warnings=["使用 Fixture 预设字段（非真实识别）"],
    )


def anchor_to_dict(f: VoucherField) -> dict:
    bbox = None
    if f.bbox_x1 is not None:
        bbox = [float(f.bbox_x1), float(f.bbox_y1), float(f.bbox_x2), float(f.bbox_y2)]
    return {
        "id": f.id,
        "field_name": f.field_name,
        "field_value": f.field_value,
        "confidence": float(f.confidence) if f.confidence is not None else 0.0,
        "page": f.page,
        "bbox": bbox,
        "raw_text": f.raw_text,
    }
