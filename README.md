# Property Revenue Dashboard — Debugging & Fix Summary

## Root Causes Identified & Fixed

### 1. Cross-Tenant Data Leak (Client B seeing Client A's numbers)
- **Root Cause 1 (Redis Cache Key Collision):** `backend/app/services/cache.py` used `cache_key = f"revenue:{property_id}"` without `tenant_id` (or period filters). Because both `tenant-a` (`Beach House Alpha`) and `tenant-b` (`Mountain Lodge Beta`) share `property_id = 'prop-001'`, whichever tenant queried `prop-001` first poisoned the cache for the other tenant.
- **Root Cause 2 (Broken DB Pool + Unscoped Mock Fallback):** `backend/app/core/database_pool.py` tried to read non-existent `settings.supabase_db_user` / `supabase_db_host` instead of `settings.database_url`, passed sync-only `QueuePool` to `create_async_engine`, and `backend/requirements.txt` lacked `greenlet` (`sqlalchemy[asyncio]`). This caused every DB query to fail silently and fall back to a hardcoded `mock_data` dictionary in `backend/app/services/reservations.py` that ignored `tenant_id`.
- **Root Cause 3 (Hardcoded Frontend Properties List):** `frontend/src/components/Dashboard.tsx` hardcoded all 5 properties across both tenants and never cleared `SecureAPI` in-memory cache on sign-in/sign-out.
- **Fix:**
  - Scoped Redis keys to `revenue:{tenant_id}:{property_id}:{year or 'all'}:{month or 'all'}`.
  - Fixed `DatabasePool` to parse `settings.database_url` (`postgresql+asyncpg://`), removed `QueuePool` from the async engine, added `sqlalchemy[asyncio]` + `greenlet` to `backend/requirements.txt`, and removed the silent cross-tenant `mock_data` fallback.
  - Added `GET /api/v1/dashboard/properties` filtered by `tenant_id` from the authenticated JWT, enforced `404` when a tenant requests a property they do not own, and cleared `SecureAPI` cache on auth state transitions.

### 2. March Revenue Discrepancy (Client A / Timezone Boundary)
- **Root Cause:** `calculate_monthly_revenue` in `backend/app/services/reservations.py` was a stub returning `Decimal('0')` and computed naive UTC month boundaries instead of the property's local IANA timezone (`properties.timezone`). For `tenant-a`'s `prop-001` (`Europe/Paris`), reservation `res-tz-1` (`2024-02-29 23:30:00+00`) is `2024-03-01 00:30:00+01:00` in Paris and belongs to March 2024.
- **Fix:** Implemented `get_month_utc_bounds(year, month, tz_name)` using `zoneinfo.ZoneInfo` to compute half-open `[start_utc, end_utc)` intervals in the property's local timezone, and added optional `month` & `year` query parameters to `GET /api/v1/dashboard/summary` and the Dashboard UI.

### 3. Cent-Level Precision Drift (Finance Team)
- **Root Cause:** `backend/app/api/v1/dashboard.py` cast `Decimal` totals to `float`, and `frontend/src/components/RevenueSummary.tsx` applied `Math.round(data.total_revenue * 100) / 100` in IEEE-754 floating point. On sub-cent reservations (`333.333 + 333.333 + 333.334`), premature rounding or float arithmetic introduces cent errors.
- **Fix:** Sum `NUMERIC(10, 3)` values in PostgreSQL / Python `Decimal`, quantize (`ROUND_HALF_UP` to 2 decimals) **only after summing**, return exact string `total_revenue` and integer `total_revenue_cents`, and format currency on the frontend directly from `total_revenue_cents` / exact decimal string splitting.

---

## Quick Start

```bash
docker compose up --build -d
```

- **Frontend:** http://localhost:3000
- **Backend API Docs:** http://localhost:8000/docs

### Test Credentials
- **Client A (Sunset Properties — `tenant-a`):** `sunset@propertyflow.com` / `client_a_2024`
- **Client B (Ocean Rentals — `tenant-b`):** `ocean@propertyflow.com` / `client_b_2024`

---

## Automated Tests

Run the backend unit & API isolation test suite inside Docker:

```bash
docker compose exec -T backend python -m unittest discover -s tests -v
```

---

## Architecture & Trade-offs
- **Minimal, Surgical Fixes:** Preserved the existing FastAPI + PostgreSQL + Redis + React/Vite architecture rather than rebuilding components.
- **String Decimal + Integer Cents:** Returning `"total_revenue": "2250.00"` alongside `total_revenue_cents: 225000` avoids JSON/JS float precision issues while keeping human-readable formatting trivial.
- **Production Next Steps:** In a multi-currency production environment, revenue aggregation should group by `currency` (rather than assuming single-currency `MAX(currency)` per property) and add DB-level PostgreSQL Row-Level Security (`SET LOCAL app.current_tenant_id`) as defense-in-depth alongside application `WHERE tenant_id = :tenant_id` filters.
