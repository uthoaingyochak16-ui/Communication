from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import models


def task_stage_summary(
    db: Session,
    start: datetime,
    end: datetime,
    executive_id: str | None = None,
    group_id: str | None = None,
    group_ids: set[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Return completed-task stage totals and real stage changes for a period."""
    # Task timestamps are stored in a timezone-naive SQL ``DateTime`` column.
    # Dashboard boundaries may be Bangladesh-time aware, so normalize the
    # boundaries to the same representation before both SQL and Python
    # comparisons. The wall-clock time remains unchanged.
    query_start = start.replace(tzinfo=None) if start.tzinfo is not None else start
    query_end = end.replace(tzinfo=None) if end.tzinfo is not None else end

    T = models.Task
    cols = (T.id, T.root_task_id, T.customer_id, T.stage, T.completed_at)

    def base():
        q = db.query(*cols).filter(T.status == "completed", T.stage != "", T.completed_at < query_end)
        if executive_id is not None:
            q = q.filter(T.assigned_to == executive_id)
        if group_id is not None:
            project_ids = db.query(models.Project.id).filter(models.Project.group_id == group_id)
            q = q.filter(or_(T.group_id == group_id, T.project_id.in_(project_ids)))
        elif group_ids is not None:
            if not group_ids:
                q = q.filter(False)
            else:
                project_ids = db.query(models.Project.id).filter(models.Project.group_id.in_(group_ids))
                q = q.filter(or_(T.group_id.in_(group_ids), T.project_id.in_(project_ids)))
        return q

    # 1) only the tasks completed inside the window (small, indexed) …
    window = base().filter(T.completed_at >= query_start).all()
    stage_counts: dict[str, int] = {}
    conversion_counts: dict[tuple[str, str], int] = {}
    if not window:
        return [], []
    roots = {r.root_task_id for r in window if r.root_task_id}
    customers = {r.customer_id for r in window if not r.root_task_id and r.customer_id}
    # 2) … plus the earlier history of just those leads, to know each one's
    # previous stage (the old code replayed every completed task ever).
    history: list = []
    chunk = 5000
    roots_l, cust_l = list(roots), list(customers)
    for i in range(0, len(roots_l), chunk):
        history += base().filter(T.completed_at < query_start, T.root_task_id.in_(roots_l[i:i + chunk])).all()
    for i in range(0, len(cust_l), chunk):
        history += base().filter(T.completed_at < query_start, T.root_task_id.is_(None), T.customer_id.in_(cust_l[i:i + chunk])).all()
    rows = sorted(history + window, key=lambda r: (r.completed_at, r.id))

    previous_stages: dict[tuple[str, object], str] = {}
    for task in rows:
        current_stage = (task.stage or "").strip()
        if not current_stage:
            continue
        context = ("root", task.root_task_id) if task.root_task_id else (("customer", task.customer_id) if task.customer_id else None)
        previous_stage = previous_stages.get(context, "") if context else ""
        if task.completed_at >= query_start:
            stage_counts[current_stage] = stage_counts.get(current_stage, 0) + 1
            if previous_stage and previous_stage != current_stage:
                key = (previous_stage, current_stage)
                conversion_counts[key] = conversion_counts.get(key, 0) + 1
        if context:
            previous_stages[context] = current_stage

    stages = [
        {"stage": stage, "count": count}
        for stage, count in sorted(stage_counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    conversions = [
        {"from_stage": source, "to_stage": target, "count": count}
        for (source, target), count in sorted(
            conversion_counts.items(), key=lambda item: (-item[1], item[0][0], item[0][1])
        )
    ]
    return stages, conversions
