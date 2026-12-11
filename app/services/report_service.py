"""审查报告数据组装与归档：五部分结构一次装配，PDF/Excel/HTML 共用同一份数据。"""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, ReportArchive
from app.rules.engine import RULE_VERSION
from app.services import document_service as doc_svc
from app.services import review_service as review_svc

TYPE_LABELS = {
    "payment": "对公付款单", "advance": "预付款单", "batch_payment": "批量付款单",
    "expense": "费用报销单", "travel": "差旅报销单",
}
LEVEL_LABELS = {
    "severe": "严重", "moderate": "中度", "info": "提示",
    "high": "高风险", "medium": "中风险", "low": "低风险",
    "unverified": "未核对", "none": "无风险",
}
ACTION_LABELS = {
    "comment": "复核批注", "rule_status": "风险项标记", "approve": "审批通过",
    "return": "退回补充材料", "reject": "驳回", "submit": "提交单据",
}
DISPOSAL = {
    "high": "建议驳回或退回补充材料，核减超额部分并复核供应商资质后重新提交",
    "medium": "建议退回申请人补充说明，由财务主管复核后决定是否付款",
    "low": "可人工确认疑点后通过，建议留存核对依据",
    "unverified": "凭证缺失，金额未做交叉核对，建议补齐凭证后重新评估",
    "none": "未发现明显风险，可按正常流程审批",
}


def next_report_no(db: Session) -> str:
    count = db.scalar(select(func.count()).select_from(ReportArchive)) or 0
    return f"RPT-{datetime.now().year}-{count + 1:04d}"


def _field_decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("¥", "").strip())
    except Exception:  # noqa: BLE001
        return None


def build_report(db: Session, doc: Document) -> dict:
    """组装报告五部分：全景摘要 / 风险结论 / 交叉核对 / 证据链 / 审批轨迹。"""
    wb = review_svc.workbench_data(db, doc)
    rules = wb["rules"]
    vouchers = wb["vouchers"]

    # 锚点 ID → 凭证文件名 / 页码 / 定位文本，供证据链清单使用
    anchor_map = {
        f["id"]: {
            "file_name": v["file_name"],
            "page": f["page"],
            "raw_text": f.get("raw_text"),
            "field_name": f["field_name"],
            "field_value": f["field_value"],
        }
        for v in vouchers for f in v["fields"]
    }

    def find_field(name: str, exclude_contract: bool = False):
        for v in vouchers:
            if exclude_contract and "合同" in v["file_name"]:
                continue
            for f in v["fields"]:
                if f["field_name"] == name:
                    return f
        return None

    declared = _field_decimal(doc.amount) or Decimal("0")
    items_total = sum(
        (_field_decimal(i["amount"]) or Decimal("0"))
        for i in wb["document"]["items"]
    )
    invoice_field = find_field("total_amount", exclude_contract=True)
    invoice_total = _field_decimal(invoice_field["field_value"]) if invoice_field else None
    contract_amount_field = find_field("contract_amount")
    contract_amount = (_field_decimal(contract_amount_field["field_value"])
                       if contract_amount_field else None)
    ratio_field = find_field("payment_ratio")
    ratio_raw = ratio_field["field_value"] if ratio_field else None
    ratio = None
    if ratio_raw:
        try:
            ratio = Decimal(str(ratio_raw).replace("%", "")) / Decimal("100")
        except Exception:  # noqa: BLE001
            ratio = None
    contract_due = contract_amount * ratio if (contract_amount is not None and ratio is not None) else None
    diff = declared - contract_due if contract_due is not None else None
    diff_pct = (diff / contract_due * 100) if (diff is not None and contract_due) else None

    cross_check = [
        {"item": "单据申报金额", "value": declared, "note": "申请人填报总额"},
        {"item": "费用明细汇总", "value": items_total,
         "note": "差额 " + str(items_total - declared)},
        {"item": "关联发票税后合计", "value": invoice_total,
         "note": "来自发票凭证识别字段" if invoice_total is not None else "未关联发票"},
        {"item": "合同约定付款金额", "value": contract_due,
         "note": f"合同总额 {contract_amount} × 付款比例 {ratio_raw}" if contract_due is not None else "未关联合同"},
        {"item": "超额/差额", "value": diff,
         "note": f"偏离度 {diff_pct:.2f}%" if diff_pct is not None else "无可比基准"},
    ]

    severe = [r for r in rules if r["level"] == "severe"]
    moderate = [r for r in rules if r["level"] == "moderate"]
    info = [r for r in rules if r["level"] == "info"]
    risk_level = doc.risk_level

    risk_details = []
    for r in rules:
        evidence = []
        for ref in r.get("evidence_refs") or []:
            a = anchor_map.get(ref)
            if a:
                evidence.append(a)
        risk_details.append({
            "rule_id": r["rule_id"],
            "level": r["level"],
            "level_label": LEVEL_LABELS.get(r["level"], r["level"]),
            "message": r["message"],
            "actual": r.get("actual"),
            "threshold": r.get("threshold"),
            "suggestion": r.get("suggestion"),
            "status": r.get("status"),
            "evidence": evidence,
        })

    review_trace = [
        {"reviewer": r["reviewer"], "action": r["action"],
         "action_label": ACTION_LABELS.get(r["action"], r["action"]),
         "comment": r.get("comment"), "created_at": r.get("created_at")}
        for r in wb["reviews"]
    ]

    report = {
        "report_no": None,  # 归档时填充
        "generated_at": None,
        "rule_version": RULE_VERSION,
        "summary": {
            "doc_no": wb["document"]["doc_no"],
            "doc_type": TYPE_LABELS.get(doc.doc_type, doc.doc_type),
            "applicant": doc.applicant,
            "department": doc.department,
            "payee": doc.payee,
            "amount": declared,
            "currency": doc.currency,
            "subject": doc.subject,
            "submitted_at": wb["document"].get("submitted_at"),
        },
        "conclusion": {
            "risk_level": risk_level,
            "risk_label": LEVEL_LABELS.get(risk_level, risk_level),
            "severe_count": len(severe),
            "moderate_count": len(moderate),
            "info_count": len(info),
            "disposal": DISPOSAL.get(risk_level, "请人工复核后决定"),
        },
        "cross_check": cross_check,
        "risk_details": risk_details,
        "review_trace": review_trace,
        "fingerprint": doc.snapshot_fingerprint,
    }
    return report


def report_fingerprint(report: dict) -> str:
    """报告内容指纹，PDF/Excel/HTML 由同一数据生成，内容一致。"""
    payload = {k: v for k, v in report.items()
               if k not in ("report_no", "generated_at")}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_archive(db: Session, doc: Document, actor: str = "system") -> ReportArchive:
    """生成报告文件并归档，已归档单据返回既有记录（不可变）。"""
    existing = db.scalar(
        select(ReportArchive).where(ReportArchive.document_id == doc.id)
    )
    if existing:
        return existing

    from app.services import report_exporters as exporters

    report = build_report(db, doc)
    report_no = next_report_no(db)
    report["report_no"] = report_no
    now = datetime.now(timezone.utc)
    report["generated_at"] = now.isoformat()
    fingerprint = report_fingerprint(report)

    pdf_path = exporters.export_pdf(report)
    excel_path = exporters.export_excel(report)

    archive = ReportArchive(
        id=str(uuid.uuid4()),
        document_id=doc.id,
        report_no=report_no,
        pdf_path=str(pdf_path),
        excel_path=str(excel_path),
        fingerprint=fingerprint,
    )
    db.add(archive)
    db.add(AuditLog(
        id=str(uuid.uuid4()), actor=actor, action="report.generate",
        target_type="document", target_id=doc.id,
        detail={"report_no": report_no, "fingerprint": fingerprint,
                "risk_level": doc.risk_level},
        rule_version=RULE_VERSION, snapshot_fingerprint=doc.snapshot_fingerprint,
    ))
    db.commit()
    db.refresh(archive)
    return archive


def list_archives(db: Session, doc_id: str | None = None) -> list[ReportArchive]:
    stmt = select(ReportArchive)
    if doc_id:
        stmt = stmt.where(ReportArchive.document_id == doc_id)
    return list(db.execute(stmt.order_by(ReportArchive.generated_at.desc())).scalars().all())


def get_archive(db: Session, archive_id: str) -> ReportArchive | None:
    return db.get(ReportArchive, archive_id)


def archive_out(a: ReportArchive) -> dict:
    return {
        "id": a.id,
        "document_id": a.document_id,
        "report_no": a.report_no,
        "fingerprint": a.fingerprint,
        "generated_at": a.generated_at.isoformat() if a.generated_at else None,
        "has_pdf": bool(a.pdf_path),
        "has_excel": bool(a.excel_path),
    }
