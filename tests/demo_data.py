"""S6 演示数据底座：凭证图片生成、一键重置、双场景数据装配。

设计目标：让端到端演示可重复跑。每次重置都把业务数据恢复到确定状态，
凭证字段与坐标锚点来自 fixtures/，不受云 API 抖动影响。

三种模式：
  ready（默认）：全部单据重建，场景一已提交并评估 → 打开页面即可演示工作台
  fresh        ：全部单据重建，场景一保持草稿 → 供人工演示「从建单开始」
  bare         ：只重建场景二与对照单据 → 供 demo_scenario1.py 从零建单回放

运行：PYTHONPATH=. .venv/bin/python tests/reset_demo.py [--mode ready|fresh|bare]
"""
from __future__ import annotations

import io
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.base import SessionLocal
from app.db.models import (
    AuditLog,
    Document,
    DocumentItem,
    DocumentSnapshot,
    ReportArchive,
    Review,
    RuleResult,
    StandardLimit,
    Voucher,
    VoucherField,
)
from app.schemas.document import DocumentCreate, StatusAction
from app.services import document_service as doc_svc
from app.services import rule_service as rule_svc
from app.services import voucher_service as voucher_svc

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
UPLOADS = ROOT / "uploads"
REPORTS = ROOT / "reports"
FONT = "/System/Library/Fonts/STHeiti Medium.ttc"


# ---------------------------------------------------------------- 凭证图片

def _fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: float,
              base: int = 26, floor: int = 12) -> ImageFont.FreeTypeFont:
    """按 bbox 宽度自适应字号，保证文本落在高亮框内且可读。"""
    size = base
    while size > floor:
        font = ImageFont.truetype(FONT, size)
        if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
            return font
        size -= 1
    return ImageFont.truetype(FONT, floor)


def render_voucher_image(vdef: dict) -> bytes:
    """按 fixture 字段的归一化 bbox 把原文画到凭证图片上。

    这样工作台的 bbox 高亮框会精确罩住对应文字，演示「点风险项 → 框出证据」。
    """
    width, height = vdef.get("image_size", [1200, 760])
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    title = Path(vdef["file_name"]).stem
    draw.text((40, 24), title, font=ImageFont.truetype(FONT, 30), fill="black")
    draw.line((40, 74, width - 40, 74), fill="#cccccc", width=2)

    def overlap_ratio(a, b) -> float:
        ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        area = (a[2] - a[0]) * (a[3] - a[1])
        return ix * iy / area if area else 0.0

    drawn: list[list[float]] = []
    for f in vdef.get("fields", []):
        bbox = f.get("bbox")
        if not bbox:
            continue
        # 同一区域可能对应多个抽取字段（如合同的 payment_ratio 与 payment_stage），
        # 只画第一条，避免文字叠在一起糊成一团
        if any(overlap_ratio(bbox, prev) > 0.3 for prev in drawn):
            continue
        drawn.append(bbox)
        x1, y1, x2, y2 = bbox
        text = f.get("raw_text") or f"{f['field_name']}: {f['field_value']}"
        font = _fit_font(draw, text, max(100, (x2 - x1) * width))
        draw.text((int(x1 * width), int(y1 * height)), text, font=font, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def scenario1_voucher_defs(data: dict) -> list[dict]:
    """场景一 fixture 里的 PDF 换成 PNG 原件，坐标锚点保持不变。"""
    out = []
    for v in data["vouchers"]:
        v = dict(v)
        if v["file_type"] == "pdf":
            v["file_name"] = Path(v["file_name"]).stem + ".png"
            v["file_type"] = "png"
            v["mime_type"] = "image/png"
        v.setdefault(
            "image_size",
            [1200, 1600] if "合同" in v["file_name"] else [1200, 760],
        )
        out.append(v)
    return out


def attach_vouchers(db: Session, doc: Document, defs: list[dict]) -> int:
    """上传凭证原件并强制走 Fixture 解析，落库字段与归一化坐标。"""
    count = 0
    for vdef in defs:
        voucher = voucher_svc.save_upload(
            db, doc,
            file_name=vdef["file_name"],
            mime_type=vdef["mime_type"],
            content=render_voucher_image(vdef),
            page_count=vdef.get("page_count", 1),
            actor="demo",
        )
        _, n = voucher_svc.parse_voucher(db, voucher, force_fixture=True)
        count += n
    return count


# ---------------------------------------------------------------- 单据装配

def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def create_doc(db: Session, spec: dict, *, status: str = "draft",
               risk_level: str = "none", items: list[dict] | None = None) -> Document:
    doc = doc_svc.create_document(
        db,
        DocumentCreate(
            doc_type=spec["doc_type"],
            applicant=spec["applicant"],
            department=spec["department"],
            payee=spec["payee"],
            amount=spec["amount"],
            currency=spec.get("currency", "CNY"),
            subject=spec.get("subject"),
            extra=spec.get("extra", {}),
            items=items or [],
        ),
        actor=spec["applicant"],
    )
    doc.doc_no = spec["doc_no"]
    doc.status = status
    doc.risk_level = risk_level
    if status != "draft":
        doc.submitted_at = datetime.now(timezone.utc)
    db.commit()
    return doc


def ensure_standards(db: Session) -> None:
    """全量 upsert 费用标准：S3 的 8 条 + 场景二新增的酒店住宿合计限额。"""
    rows = [
        ("销售部", "一线城市", "经理", "住宿费", 800, 0),
        ("销售部", "一线城市", "普通员工", "住宿费", 600, 0),
        ("销售部", "二线城市", "经理", "住宿费", 600, 0),
        ("销售部", "二线城市", "普通员工", "住宿费", 450, 0),
        ("销售部", "二线城市", "普通员工", "交通费", 1500, 0),
        ("销售部", "二线城市", "普通员工", "每日补贴", 120, 120),
        ("市场部", "一线城市", "经理", "住宿费", 800, 0),
        ("市场部", "二线城市", "普通员工", "住宿费", 450, 0),
    ]
    s2 = load_fixture("scenario2.json")["standard_limit"]
    rows.append((s2["department"], s2["city_level"], s2["staff_level"],
                 s2["category"], s2["max_amount"], 0))
    for department, city, staff, category, max_amount, allowance in rows:
        item = db.scalar(select(StandardLimit).where(
            StandardLimit.department == department,
            StandardLimit.city_level == city,
            StandardLimit.staff_level == staff,
            StandardLimit.category == category,
        ))
        if item is None:
            item = StandardLimit(
                id=str(uuid.uuid4()), department=department,
                city_level=city, staff_level=staff, category=category,
            )
            db.add(item)
        item.max_amount = max_amount
        item.daily_allowance = allowance
    db.commit()


def build_scenario2(db: Session) -> Document:
    """场景二：上月已报销单（重复发票来源）+ 本单（超标 + 重复）。"""
    data = load_fixture("scenario2.json")
    prior = data["prior_document"]
    prior_doc = create_doc(db, prior, status=prior["status"], risk_level="none",
                           items=prior["items"])
    attach_vouchers(db, prior_doc, prior["vouchers"])

    doc = create_doc(db, data["document"], status="submitted",
                     items=data["items"])
    attach_vouchers(db, doc, data["vouchers"])
    rule_svc.evaluate_document(db, doc, actor="system")
    return doc


def build_aux(db: Session) -> Document:
    """辅助单据：预付款单，让台账与大盘有更多状态样本。"""
    return create_doc(
        db,
        {
            "doc_no": "FK-2026-0088", "doc_type": "advance", "applicant": "王五",
            "department": "采购部", "payee": "北京优质IT服务有限公司",
            "amount": 120000, "subject": "设备采购预付款",
            "extra": {},
        },
        status="reviewing", risk_level="low",
        items=[{"name": "设备预付款", "quantity": 1, "unit_price": 120000,
                "amount": 120000, "category": "设备采购"}],
    )


def build_scenario1(db: Session, *, submit: bool) -> Document:
    data = load_fixture("scenario1.json")
    doc = create_doc(db, data["document"], status="draft", items=data["items"])
    attach_vouchers(db, doc, scenario1_voucher_defs(data))
    if submit:
        doc_svc.change_status(
            db, doc, StatusAction(action="submit", actor=data["document"]["applicant"])
        )
        rule_svc.evaluate_document(db, doc, actor="system")
    return doc


# ---------------------------------------------------------------- 重置入口

def _clean_disk_outputs() -> None:
    for directory in (UPLOADS, REPORTS):
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if path.is_file():
                try:
                    path.unlink()
                except OSError:
                    pass


def reset(mode: str = "ready") -> dict:
    """清空业务数据并重建演示场景；配置库（标准/基准价/名录）保留。"""
    if mode not in ("ready", "fresh", "bare"):
        raise ValueError("mode 仅支持 ready / fresh / bare")

    _clean_disk_outputs()
    with SessionLocal() as db:
        # 子表优先，避免外键约束；报告归档必须先于单据删除
        for model in (ReportArchive, Review, RuleResult, VoucherField, Voucher,
                      DocumentItem, DocumentSnapshot, AuditLog, Document):
            db.execute(delete(model))
        db.commit()

        ensure_standards(db)
        doc2 = build_scenario2(db)
        build_aux(db)
        doc1 = build_scenario1(db, submit=(mode == "ready")) if mode != "bare" else None

        total = db.scalar(select(func.count()).select_from(Document)) or 0
        db.commit()
        result = {
            "mode": mode,
            "scenario1": doc1.doc_no if doc1 else None,
            "scenario1_status": doc1.status if doc1 else None,
            "scenario2": doc2.doc_no,
            "scenario2_risk": doc2.risk_level,
            "documents": total,
        }
    return result
