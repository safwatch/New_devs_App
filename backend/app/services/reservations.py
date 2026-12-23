from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import logging

from sqlalchemy import text
from app.core.database_pool import db_pool

logger = logging.getLogger(__name__)

TWO_PLACES = Decimal("0.01")


def get_month_utc_bounds(year: int, month: int, tz_name: str) -> Tuple[datetime, datetime]:
    """
    Compute the half-open [start_utc, end_utc) interval for a calendar month
    in the property's local IANA timezone.
    """
    if month < 1 or month > 12:
        raise ValueError(f"Month must be between 1 and 12, got {month}")

    try:
        tz = ZoneInfo(tz_name or "UTC")
    except ZoneInfoNotFoundError:
        logger.warning(f"Unknown timezone '{tz_name}', falling back to UTC")
        tz = ZoneInfo("UTC")

    start_local = datetime(year, month, 1, 0, 0, 0, tzinfo=tz)
    if month == 12:
        end_local = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=tz)
    else:
        end_local = datetime(year, month + 1, 1, 0, 0, 0, tzinfo=tz)

    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def quantize_currency(amount: Decimal) -> Decimal:
    """Round a summed Decimal revenue amount to 2 decimal places using HALF_UP."""
    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


async def get_tenant_properties(tenant_id: str, db_session=None) -> List[Dict[str, Any]]:
    """Return all properties belonging to the given tenant_id."""
    if db_session is None:
        await db_pool.initialize()
        if not db_pool.session_factory:
            raise RuntimeError("Database pool not available")
        async with db_pool.get_session() as session:
            return await get_tenant_properties(tenant_id, db_session=session)

    query = text(
        """
        SELECT id, name, timezone
        FROM properties
        WHERE tenant_id = :tenant_id
        ORDER BY id ASC
        """
    )
    result = await db_session.execute(query, {"tenant_id": tenant_id})
    rows = result.fetchall()
    return [
        {"id": row.id, "name": row.name, "timezone": row.timezone}
        for row in rows
    ]


async def calculate_monthly_revenue(
    property_id: str,
    month: int,
    year: int,
    tenant_id: str,
    db_session=None,
) -> Decimal:
    """
    Calculates revenue for a specific month in the property's local timezone.
    """
    summary = await calculate_total_revenue(
        property_id=property_id,
        tenant_id=tenant_id,
        month=month,
        year=year,
        db_session=db_session,
    )
    return Decimal(summary["total"])


async def calculate_total_revenue(
    property_id: str,
    tenant_id: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
    db_session=None,
) -> Dict[str, Any]:
    """
    Aggregates revenue from PostgreSQL for a property owned by tenant_id.
    Uses exact Decimal arithmetic and property-local timezone month boundaries.
    """
    if (month is None) != (year is None):
        raise ValueError("Both month and year must be provided together")

    if db_session is None:
        await db_pool.initialize()
        if not db_pool.session_factory:
            raise RuntimeError("Database pool not available")
        async with db_pool.get_session() as session:
            return await calculate_total_revenue(
                property_id=property_id,
                tenant_id=tenant_id,
                month=month,
                year=year,
                db_session=session,
            )

    prop_query = text(
        """
        SELECT id, name, timezone
        FROM properties
        WHERE id = :property_id AND tenant_id = :tenant_id
        """
    )
    prop_res = await db_session.execute(
        prop_query, {"property_id": property_id, "tenant_id": tenant_id}
    )
    prop_row = prop_res.fetchone()
    if not prop_row:
        raise LookupError(f"Property '{property_id}' not found for tenant '{tenant_id}'")

    property_tz = prop_row.timezone or "UTC"
    params: Dict[str, Any] = {
        "property_id": property_id,
        "tenant_id": tenant_id,
    }

    date_filter = ""
    if month is not None and year is not None:
        start_utc, end_utc = get_month_utc_bounds(year, month, property_tz)
        date_filter = "AND check_in_date >= :start_utc AND check_in_date < :end_utc"
        params["start_utc"] = start_utc
        params["end_utc"] = end_utc

    agg_query = text(
        f"""
        SELECT
            COALESCE(SUM(total_amount), 0) AS total_revenue,
            COUNT(*) AS reservation_count,
            COALESCE(MAX(currency), 'USD') AS currency
        FROM reservations
        WHERE property_id = :property_id
          AND tenant_id = :tenant_id
          {date_filter}
        """
    )
    result = await db_session.execute(agg_query, params)
    row = result.fetchone()

    raw_total = Decimal(str(row.total_revenue)) if row and row.total_revenue is not None else Decimal("0")
    quantized_total = quantize_currency(raw_total)
    total_cents = int(quantized_total * 100)
    count = int(row.reservation_count) if row and row.reservation_count is not None else 0
    currency = (row.currency if row and row.currency else "USD")

    return {
        "property_id": property_id,
        "property_name": prop_row.name,
        "tenant_id": tenant_id,
        "timezone": property_tz,
        "month": month,
        "year": year,
        "total": format(quantized_total, "f"),
        "total_exact": format(raw_total, "f"),
        "total_cents": total_cents,
        "currency": currency,
        "count": count,
    }
