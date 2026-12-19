"""Sales reports based on order totals and saved line-item prices."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func, select

from app.database import db
from app.database.db import orders, order_items, menu
from app.database.tenant_context import get_tenant_id
from app.domain.order_status import COMPLETED


async def sales_report(start, end):
    """Return inclusive UTC calendar dates. The caller validates the range."""
    lower = datetime.combine(start, time.min)
    upper = datetime.combine(end + timedelta(days=1), time.min)
    conditions = [orders.c.created_at >= lower, orders.c.created_at < upper]
    if db.tenant_schema_ready:
        conditions.append(orders.c.tenant_id == get_tenant_id())
    daily = select(
        func.date(orders.c.created_at).label("day"), orders.c.status,
        func.count(orders.c.id).label("count"),
        func.sum(orders.c.total_price).label("amount"),
    ).where(*conditions).group_by(func.date(orders.c.created_at), orders.c.status)
    top = select(
        menu.c.id, menu.c.name,
        func.sum(order_items.c.quantity).label("quantity"),
        func.sum(order_items.c.quantity * order_items.c.price).label("amount"),
    ).select_from(order_items.join(orders, order_items.c.order_id == orders.c.id)
                  .join(menu, order_items.c.menu_id == menu.c.id))
    top = top.where(*conditions, orders.c.status == COMPLETED)
    if db.tenant_schema_ready:
        top = top.where(order_items.c.tenant_id == get_tenant_id(), menu.c.tenant_id == get_tenant_id())
    top = top.group_by(menu.c.id, menu.c.name).order_by(
        func.sum(order_items.c.quantity).desc(), menu.c.id
    ).limit(10)
    async with db.engine.connect() as connection:
        daily_rows = (await connection.execute(daily)).fetchall()
        top_rows = (await connection.execute(top)).fetchall()
    days = {}
    statuses = {}
    revenue = Decimal(0)
    completed_count = 0
    for row in daily_rows:
        day = str(row.day)
        entry = days.setdefault(day, {"date": day, "orders": 0, "completed": 0, "revenue": Decimal(0)})
        entry["orders"] += row.count
        statuses[row.status or "Не указан"] = statuses.get(row.status or "Не указан", 0) + row.count
        if row.status == COMPLETED:
            entry["completed"] += row.count
            entry["revenue"] += row.amount or Decimal(0)
            revenue += row.amount or Decimal(0)
            completed_count += row.count
    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "orders": sum(statuses.values()), "completed": completed_count,
        "revenue": float(revenue),
        "average_completed": float(revenue / completed_count) if completed_count else 0,
        "statuses": statuses,
        "daily": [{**days[key], "revenue": float(days[key]["revenue"])} for key in sorted(days)],
        "top_items": [{"id": row.id, "name": row.name, "quantity": int(row.quantity),
                       "revenue": float(row.amount)} for row in top_rows],
    }
