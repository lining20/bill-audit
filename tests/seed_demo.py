"""写入 S1 演示数据：场景一高风险单据 + 两条辅助单据。

运行：PYTHONPATH=. .venv/bin/python tests/seed_demo.py
重复运行不会插入重复数据。
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.db.base import SessionLocal
from app.db.models import Document
from app.schemas.document import DocumentCreate
from app.services import document_service as svc

ROOT = Path(__file__).resolve().parent.parent


def seed() -> None:
    fixture = json.loads((ROOT / "fixtures" / "scenario1.json").read_text(encoding="utf-8"))

    with SessionLocal() as db:
        existing = set(db.scalars(select(Document.doc_no)).all())

        if "BK-2026-0012" not in existing:
            doc_data = fixture["document"]
            doc = svc.create_document(
                db,
                DocumentCreate(
                    doc_type=doc_data["doc_type"],
                    applicant=doc_data["applicant"],
                    department=doc_data["department"],
                    payee=doc_data["payee"],
                    amount=doc_data["amount"],
                    currency=doc_data["currency"],
                    subject=doc_data["subject"],
                    extra=doc_data["extra"],
                    items=fixture["items"],
                ),
                actor="zhangsan",
            )
            doc.doc_no = "BK-2026-0012"
            doc.status = "submitted"
            doc.risk_level = "high"
            doc.submitted_at = datetime.now(timezone.utc)
            db.commit()
            print("seeded BK-2026-0012 (high / submitted)")

        extras = [
            {
                "doc_no": "BX-2026-0331", "doc_type": "travel", "applicant": "李四",
                "department": "销售部", "payee": "李四", "amount": 6800,
                "subject": "跨区域长途出差费用报销", "risk_level": "medium",
                "status": "submitted", "items": [{"name": "住宿费", "quantity": 3, "unit_price": 1800, "amount": 5400}],
            },
            {
                "doc_no": "FK-2026-0088", "doc_type": "advance", "applicant": "王五",
                "department": "采购部", "payee": "某设备供应商", "amount": 120000,
                "subject": "设备采购预付款", "risk_level": "low",
                "status": "reviewing", "items": [{"name": "设备预付款", "quantity": 1, "unit_price": 120000, "amount": 120000}],
            },
        ]
        for item in extras:
            if item["doc_no"] in existing:
                continue
            doc = svc.create_document(
                db,
                DocumentCreate(
                    doc_type=item["doc_type"], applicant=item["applicant"],
                    department=item["department"], payee=item["payee"],
                    amount=item["amount"], subject=item["subject"], items=item["items"],
                ),
                actor="demo",
            )
            doc.doc_no = item["doc_no"]
            doc.risk_level = item["risk_level"]
            doc.status = item["status"]
            doc.submitted_at = datetime.now(timezone.utc)
            db.commit()
            print("seeded", item["doc_no"])

        print("演示数据就绪")


if __name__ == "__main__":
    seed()
