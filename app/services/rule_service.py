"""规则评估服务：加载上下文、执行规则、落库、评级、审计。"""
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, RuleResult as RuleResultModel
from app.rules import amount_rules, integrity_rules, risk_rules  # noqa: F401 - 注册规则
from app.rules.engine import (
    RULE_VERSION, RuleResult, assess_risk_level, evaluate_all, load_context,
)


def evaluate_document(db: Session, doc: Document, actor: str = "system") -> dict:
    """对单据执行全部规则，结果落库并更新风险等级。"""
    ctx = load_context(db, doc)
    results = evaluate_all(ctx)
    level = assess_risk_level(results)

    # 清除旧结果（重跑时幂等）；保留人工已确认/已忽略的标记，避免复核成果被重跑冲掉
    old_marks = {
        (old.rule_id, old.message): old.status
        for old in db.execute(
            select(RuleResultModel).where(RuleResultModel.document_id == doc.id)
        ).scalars().all()
        if old.status in ("confirmed", "ignored")
    }
    db.execute(delete(RuleResultModel).where(RuleResultModel.document_id == doc.id))
    for r in results:
        db.add(RuleResultModel(
            id=str(uuid.uuid4()),
            document_id=doc.id,
            rule_id=r.rule_id,
            level=r.level,
            message=r.message,
            actual=r.actual,
            threshold=r.threshold,
            evidence_refs=r.evidence_refs,
            suggestion=r.suggestion,
            status=old_marks.get((r.rule_id, r.message), "pending"),
        ))

    old_level = doc.risk_level
    doc.risk_level = level
    db.add(AuditLog(
        id=str(uuid.uuid4()), actor=actor, action="rules.evaluate",
        target_type="document", target_id=doc.id,
        detail={
            "rule_version": RULE_VERSION,
            "result_count": len(results),
            "severe": sum(1 for r in results if r.level == "severe"),
            "moderate": sum(1 for r in results if r.level == "moderate"),
            "from_level": old_level, "to_level": level,
        },
        rule_version=RULE_VERSION,
    ))
    db.commit()
    db.refresh(doc)

    return {
        "document_id": doc.id,
        "risk_level": level,
        "rule_version": RULE_VERSION,
        "result_count": len(results),
        "results": [r.__dict__ for r in results],
    }


def get_results(db: Session, doc_id: str) -> list[RuleResultModel]:
    return list(db.execute(
        select(RuleResultModel)
        .where(RuleResultModel.document_id == doc_id)
        .order_by(RuleResultModel.created_at)
    ).scalars().all())
