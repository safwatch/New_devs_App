import json
import logging
import os
from typing import Any, Dict, Optional

import redis.asyncio as redis

logger = logging.getLogger(__name__)

# Initialize Redis client (typically configured centrally).
redis_client = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))


def build_revenue_cache_key(
    tenant_id: str,
    property_id: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
) -> str:
    """Build a strictly tenant-scoped and filter-scoped Redis cache key."""
    return f"revenue:{tenant_id}:{property_id}:{year or 'all'}:{month or 'all'}"


async def get_revenue_summary(
    property_id: str,
    tenant_id: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Fetches revenue summary, utilizing tenant-isolated caching to improve performance.
    """
    cache_key = build_revenue_cache_key(tenant_id, property_id, month=month, year=year)

    try:
        cached = await redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.warning(f"Redis read failed for {cache_key}: {e}")

    from app.services.reservations import calculate_total_revenue

    result = await calculate_total_revenue(
        property_id=property_id,
        tenant_id=tenant_id,
        month=month,
        year=year,
    )

    try:
        await redis_client.setex(cache_key, 300, json.dumps(result))
    except Exception as e:
        logger.warning(f"Redis write failed for {cache_key}: {e}")

    return result
