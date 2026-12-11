"""凭证上传、解析与以图生单预填 API。"""
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db.base import get_db
from app.db.models import Document
from app.schemas.voucher import (
    ParseResult,
    PrefillField,
    PrefillResult,
    VoucherListOut,
    VoucherOut,
)
from app.services import document_service as doc_svc
from app.services import voucher_service as svc
from app.services.llm_adapter import DOC_TYPE_LABELS, extract_prefill

router = APIRouter(prefix="/vouchers", tags=["vouchers"])


def _get_doc_or_404(db: Session, doc_id: str) -> Document:
    doc = doc_svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    return doc


def _get_voucher_or_404(db: Session, voucher_id: str):
    voucher = svc.get_voucher(db, voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail="凭证不存在")
    return voucher


def _voucher_out(voucher) -> VoucherOut:
    return VoucherOut(
        id=voucher.id,
        document_id=voucher.document_id,
        file_name=voucher.file_name,
        file_type=voucher.file_type,
        mime_type=voucher.mime_type,
        page_count=voucher.page_count,
        parse_status=voucher.parse_status,
        fields=[svc.anchor_to_dict(f) for f in voucher.fields],
        created_at=voucher.created_at,
    )


@router.post("/upload", response_model=VoucherOut, status_code=status.HTTP_201_CREATED)
async def upload_voucher(
    document_id: str = Form(...),
    file: UploadFile = File(...),
    page_count: int = Form(1),
    db: Session = Depends(get_db),
):
    """上传凭证附件到指定单据。"""
    _get_doc_or_404(db, document_id)
    content = await file.read()
    try:
        voucher = svc.save_upload(
            db,
            _get_doc_or_404(db, document_id),
            file_name=file.filename or "untitled",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
            page_count=page_count,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _voucher_out(voucher)


@router.get("/document/{document_id}", response_model=VoucherListOut)
def list_vouchers(document_id: str, db: Session = Depends(get_db)):
    """列出单据下所有凭证（含字段锚点）。"""
    _get_doc_or_404(db, document_id)
    vouchers = svc.list_vouchers(db, document_id)
    return VoucherListOut(total=len(vouchers), items=[_voucher_out(v) for v in vouchers])


@router.post("/{voucher_id}/parse", response_model=ParseResult)
def parse_voucher(
    voucher_id: str,
    source: str | None = None,
    db: Session = Depends(get_db),
):
    """触发凭证解析：云 API 优先，失败自动降级 Fixture。

    source=fixture 时强制使用预设字段，用于演示回放保证结果确定性。
    """
    if source not in (None, "fixture", "model"):
        raise HTTPException(status_code=400, detail="source 仅支持 fixture / model")
    voucher = _get_voucher_or_404(db, voucher_id)
    result, count = svc.parse_voucher(db, voucher, force_fixture=(source == "fixture"))
    return ParseResult(
        voucher_id=voucher.id,
        parse_status=voucher.parse_status,
        field_count=count,
        fields=[svc.anchor_to_dict(f) for f in voucher.fields],
        source=result.source,
        warnings=result.warnings,
    )


@router.get("/{voucher_id}/file")
def download_voucher(voucher_id: str, db: Session = Depends(get_db)):
    """下载凭证原件。"""
    voucher = _get_voucher_or_404(db, voucher_id)
    path = Path(voucher.storage_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path, filename=voucher.file_name, media_type=voucher.mime_type)


@router.delete("/{voucher_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_voucher(voucher_id: str, db: Session = Depends(get_db)):
    voucher = _get_voucher_or_404(db, voucher_id)
    svc.delete_voucher(db, voucher)


@router.post("/prefill", response_model=PrefillResult)
async def prefill_from_image(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """以图生单：上传单据图片，抽取字段预填新建表单（不做全自动建档）。"""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件为空")
    mime = file.content_type or "image/png"
    file_type = svc.detect_file_type(mime, file.filename or "")
    if file_type is None or file_type == "pdf":
        raise HTTPException(status_code=400, detail="仅支持 PNG/JPG 单据图片")

    warnings: list[str] = []
    fields: list[PrefillField] = []
    doc_type_suggestion = None
    items: list[dict] = []

    if not settings.studio_model_key:
        warnings.append("未配置模型 key，无法识别，请手工填写")
        return PrefillResult(
            success=False, source="none", warnings=warnings,
            message="未配置模型 key，请手工填写单据信息",
        )

    try:
        result, prefill = extract_prefill(content, mime)
    except Exception as exc:  # noqa: BLE001
        return PrefillResult(
            success=False, source="model",
            warnings=[f"识别失败: {type(exc).__name__}"],
            message="识别失败，请手工填写单据信息",
        )

    warnings.extend(result.warnings)
    values = prefill.get("values", {})
    confidences = prefill.get("confidences", {})

    field_labels = {
        "doc_type": "单据类型", "doc_no": "单据编号", "applicant": "申请人",
        "department": "所属部门", "payee": "收款单位", "bank_account": "银行账号",
        "purpose": "申请事由", "amount": "申报金额", "currency": "币种",
        "date": "申请日期", "contract_no": "合同编号",
    }
    for name, value in values.items():
        if name in ("doc_type_label",):
            continue
        conf = float(confidences.get(name, 0.8))
        fields.append(PrefillField(
            field=name,
            label=field_labels.get(name, name),
            value=value,
            confidence=round(conf, 4),
            low_confidence=conf < 0.85,
            needs_review=conf < 0.85,
        ))

    raw_type = values.get("doc_type")
    label = values.get("doc_type_label") or DOC_TYPE_LABELS.get(raw_type, raw_type or "")
    if raw_type:
        doc_type_suggestion = {
            "doc_type": raw_type,
            "label": label,
            "confidence": float(confidences.get("doc_type", 0.8)),
        }

    low_count = sum(1 for f in fields if f.low_confidence)
    if low_count:
        warnings.append(f"{low_count} 个字段置信度较低，已高亮请人工核对")

    return PrefillResult(
        success=bool(fields),
        source=result.source,
        doc_type=doc_type_suggestion,
        fields=fields,
        items=items,
        warnings=warnings,
        message="识别完成，请核对后保存" if fields else "未识别到有效字段，请手工填写",
    )
