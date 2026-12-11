"""审查报告与审计追溯 API：生成、检索、在线预览、PDF/Excel 下载。"""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.services import document_service as doc_svc
from app.services import report_exporters as exporters
from app.services import report_service as svc

router = APIRouter(prefix="/reports", tags=["reports"])


def _get_archive_or_404(db: Session, archive_id: str):
    archive = svc.get_archive(db, archive_id)
    if archive is None:
        raise HTTPException(status_code=404, detail="报告不存在")
    return archive


@router.post("/generate/{doc_id}", response_model=dict)
def generate(doc_id: str, actor: str = "finance-reviewer", db: Session = Depends(get_db)):
    """为单据生成审查报告并归档（同一单据仅生成一次，不可变）。"""
    doc = doc_svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    archive = svc.generate_archive(db, doc, actor)
    return svc.archive_out(archive)


@router.get("/audit/{doc_id}", response_model=list[dict])
def audit_trail(doc_id: str, db: Session = Depends(get_db)):
    """单据全链路审计轨迹：操作人、动作、时间、规则版本、快照指纹。"""
    doc = doc_svc.get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    from app.services.review_service import list_audit

    return [
        {
            "id": a.id, "actor": a.actor, "action": a.action,
            "target_type": a.target_type, "target_id": a.target_id,
            "detail": a.detail, "rule_version": a.rule_version,
            "snapshot_fingerprint": a.snapshot_fingerprint,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in list_audit(db, doc_id)
    ]


@router.get("", response_model=list[dict])
def list_reports(doc_id: str | None = None, db: Session = Depends(get_db)):
    return [svc.archive_out(a) for a in svc.list_archives(db, doc_id)]


@router.get("/{archive_id}", response_model=dict)
def get_report(archive_id: str, db: Session = Depends(get_db)):
    return svc.archive_out(_get_archive_or_404(db, archive_id))


@router.get("/{archive_id}/preview", response_class=HTMLResponse)
def preview(archive_id: str, db: Session = Depends(get_db)):
    """在线预览富文本报告，内容与 PDF/Excel 一致。"""
    archive = _get_archive_or_404(db, archive_id)
    doc = doc_svc.get_document(db, archive.document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="单据不存在")
    report = svc.build_report(db, doc)
    report["report_no"] = archive.report_no
    report["generated_at"] = (
        archive.generated_at.isoformat() if archive.generated_at else ""
    )
    report["fingerprint"] = archive.fingerprint
    return HTMLResponse(exporters.render_html(report))


@router.get("/{archive_id}/pdf")
def download_pdf(archive_id: str, db: Session = Depends(get_db)):
    archive = _get_archive_or_404(db, archive_id)
    path = Path(archive.pdf_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF 文件不存在")
    return FileResponse(
        str(path), media_type="application/pdf", filename=f"{archive.report_no}.pdf"
    )


@router.get("/{archive_id}/excel")
def download_excel(archive_id: str, db: Session = Depends(get_db)):
    archive = _get_archive_or_404(db, archive_id)
    path = Path(archive.excel_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Excel 文件不存在")
    return FileResponse(
        str(path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"{archive.report_no}.xlsx",
    )
