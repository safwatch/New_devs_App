from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.auth import authenticate_request as get_current_user
from app.models.auth import AuthenticatedUser
from app.services.cache import get_revenue_summary
from app.services.reservations import get_tenant_properties

router = APIRouter()


@router.get("/dashboard/properties")
async def list_dashboard_properties(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    tenant_id = getattr(current_user, "tenant_id", None)
    if not tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context required")

    return await get_tenant_properties(tenant_id)


@router.get("/dashboard/summary")
async def get_dashboard_summary(
    property_id: str,
    month: Optional[int] = Query(default=None, ge=1, le=12),
    year: Optional[int] = Query(default=None, ge=2000, le=2100),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> Dict[str, Any]:
    tenant_id = getattr(current_user, "tenant_id", None)
    if not tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context required")

    if (month is None) != (year is None):
        raise HTTPException(
            status_code=422,
            detail="Both 'month' and 'year' query parameters must be provided together",
        )

    try:
        revenue_data = await get_revenue_summary(
            property_id=property_id,
            tenant_id=tenant_id,
            month=month,
            year=year,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "property_id": revenue_data["property_id"],
        "property_name": revenue_data.get("property_name"),
        "timezone": revenue_data.get("timezone", "UTC"),
        "month": revenue_data.get("month"),
        "year": revenue_data.get("year"),
        "total_revenue": revenue_data["total"],
        "total_revenue_cents": revenue_data["total_cents"],
        "currency": revenue_data["currency"],
        "reservations_count": revenue_data["count"],
    }
