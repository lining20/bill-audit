"""为规则引擎准备标准库、市场基准价、供应商风险名录种子数据。

数据来源：fixtures/scenario1.json + 通用差旅/招待标准。
运行：.venv/bin/python tests/seed_rules.py
可重复运行：按业务主键 upsert，不重复插入。
"""
import json
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import SessionLocal
from app.db.models import MarketPrice, StandardLimit, SupplierRisk

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "scenario1.json"


def upsert_standard(db: Session, *, department, city_level, staff_level, category,
                    max_amount, daily_allowance=0):
    item = db.scalar(select(StandardLimit).where(
        StandardLimit.department == department,
        StandardLimit.city_level == city_level,
        StandardLimit.staff_level == staff_level,
        StandardLimit.category == category,
    ))
    if item is None:
        item = StandardLimit(id=str(uuid.uuid4()), department=department,
                             city_level=city_level, staff_level=staff_level,
                             category=category)
        db.add(item)
    item.max_amount = max_amount
    item.daily_allowance = daily_allowance


def upsert_market(db: Session, *, item_name, lower, upper, spec=None):
    item = db.scalar(select(MarketPrice).where(
        MarketPrice.item_name == item_name, MarketPrice.spec == spec))
    if item is None:
        item = MarketPrice(id=str(uuid.uuid4()), item_name=item_name, spec=spec)
        db.add(item)
    item.lower_bound = lower
    item.upper_bound = upper


def upsert_supplier(db: Session, *, name, status, tags, account_changed=False):
    item = db.scalar(select(SupplierRisk).where(SupplierRisk.supplier_name == name))
    if item is None:
        item = SupplierRisk(id=str(uuid.uuid4()), supplier_name=name)
        db.add(item)
    item.operating_status = status
    item.risk_tags = tags
    item.account_changed = account_changed


def main():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    db = SessionLocal()
    try:
        # 供应商风险：直接来自场景一
        sr = fixture["supplier_risk"]
        upsert_supplier(
            db, name=sr["supplier_name"], status=sr["operating_status"],
            tags=sr["risk_tags"], account_changed=sr["account_changed"],
        )
        # 另一家正常供应商，用于对照
        upsert_supplier(db, name="北京优质IT服务有限公司", status="normal",
                        tags=[], account_changed=False)

        # 差旅标准：城市等级 × 职级 × 类别
        standards = [
            ("销售部", "一线城市", "经理", "住宿费", 800, 0),
            ("销售部", "一线城市", "普通员工", "住宿费", 600, 0),
            ("销售部", "二线城市", "经理", "住宿费", 600, 0),
            ("销售部", "二线城市", "普通员工", "住宿费", 450, 0),
            ("销售部", "二线城市", "普通员工", "交通费", 1500, 0),
            ("销售部", "二线城市", "普通员工", "每日补贴", 120, 120),
            ("市场部", "一线城市", "经理", "住宿费", 800, 0),
            ("市场部", "二线城市", "普通员工", "住宿费", 450, 0),
        ]
        for row in standards:
            upsert_standard(db, department=row[0], city_level=row[1],
                            staff_level=row[2], category=row[3],
                            max_amount=row[4], daily_allowance=row[5])

        # 市场基准价
        upsert_market(db, item_name="技术服务费", lower=300000, upper=450000,
                      spec="年度市场推广系统开发")
        upsert_market(db, item_name="市场调研服务", lower=50000, upper=100000)
        upsert_market(db, item_name="办公电脑", lower=4000, upper=8000, spec="标准配置")

        db.commit()
        print("种子数据完成：")
        print(f"  StandardLimit: {db.scalar(select(func.count()).select_from(StandardLimit))}")
        print(f"  MarketPrice:   {db.scalar(select(func.count()).select_from(MarketPrice))}")
        print(f"  SupplierRisk:  {db.scalar(select(func.count()).select_from(SupplierRisk))}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
