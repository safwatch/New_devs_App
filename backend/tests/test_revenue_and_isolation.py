import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from jose import jwt

from app.config import settings
from app.core.database_pool import DatabasePool
from app.core.tenant_resolver import TenantResolver
from app.main import app
from app.models.auth import AuthenticatedUser
from app.services.cache import build_revenue_cache_key, get_revenue_summary
from app.services.reservations import get_month_utc_bounds, quantize_currency


class TestRevenueAndIsolationUnit(unittest.TestCase):
    def test_cache_key_is_tenant_and_period_scoped(self):
        key_a = build_revenue_cache_key("tenant-a", "prop-001")
        key_b = build_revenue_cache_key("tenant-b", "prop-001")
        key_a_mar = build_revenue_cache_key("tenant-a", "prop-001", month=3, year=2024)

        self.assertNotEqual(key_a, key_b)
        self.assertNotEqual(key_a, key_a_mar)
        self.assertIn("tenant-a", key_a)
        self.assertIn("tenant-b", key_b)

    def test_timezone_month_bounds_paris_includes_utc_feb29_2330(self):
        start_utc, end_utc = get_month_utc_bounds(2024, 3, "Europe/Paris")
        self.assertEqual(start_utc, datetime(2024, 2, 29, 23, 0, 0, tzinfo=timezone.utc))
        # Europe/Paris switches to CEST (UTC+2) on 2024-03-31, so 2024-04-01 00:00+02:00 == 2024-03-31 22:00 UTC
        self.assertEqual(end_utc, datetime(2024, 3, 31, 22, 0, 0, tzinfo=timezone.utc))

        res_tz_1 = datetime(2024, 2, 29, 23, 30, 0, tzinfo=timezone.utc)
        self.assertTrue(start_utc <= res_tz_1 < end_utc)

    def test_timezone_month_bounds_new_york_excludes_early_utc_march1(self):
        start_utc, _ = get_month_utc_bounds(2024, 3, "America/New_York")
        self.assertEqual(start_utc, datetime(2024, 3, 1, 5, 0, 0, tzinfo=timezone.utc))

        early_utc = datetime(2024, 3, 1, 3, 0, 0, tzinfo=timezone.utc)
        self.assertFalse(early_utc >= start_utc)

    def test_decimal_quantization_preserves_subcent_sum(self):
        total = Decimal("333.333") + Decimal("333.333") + Decimal("333.334")
        quantized = quantize_currency(total)
        self.assertEqual(quantized, Decimal("1000.00"))
        self.assertEqual(format(quantized, "f"), "1000.00")

    def test_database_pool_builds_asyncpg_url_from_database_url(self):
        url = DatabasePool._build_async_database_url()
        self.assertTrue(url.startswith("postgresql+asyncpg://"))

    def test_tenant_resolver_fail_closed_and_jwt_extraction(self):
        async def run():
            # 1. Verified JWT claim takes priority
            tok_custom = jwt.encode(
                {
                    "id": "u-99",
                    "email": "custom@example.com",
                    "app_metadata": {"tenant_id": "tenant-custom"},
                    "aud": "authenticated",
                    "exp": datetime.now(timezone.utc) + timedelta(hours=1),
                },
                settings.secret_key,
                algorithm="HS256",
            )
            self.assertEqual(
                await TenantResolver.resolve_tenant_id("u-99", "custom@example.com", token=tok_custom),
                "tenant-custom",
            )

            # 2. Known challenge emails resolve deterministically
            self.assertEqual(
                await TenantResolver.resolve_tenant_id("u-a", "sunset@propertyflow.com"),
                "tenant-a",
            )
            self.assertEqual(
                await TenantResolver.resolve_tenant_id("u-b", "ocean@propertyflow.com"),
                "tenant-b",
            )

            # 3. Unknown user without tenant claim MUST fail closed (None, NOT 'tenant-a')
            self.assertIsNone(
                await TenantResolver.resolve_tenant_id("u-unknown", "intruder@example.com")
            )

        asyncio.run(run())

    def test_cache_does_not_leak_between_tenants(self):
        store = {}

        async def fake_get(k):
            return store.get(k)

        async def fake_setex(k, ttl, v):
            store[k] = v

        async def fake_calc(property_id, tenant_id, month=None, year=None):
            if tenant_id == "tenant-a":
                return {
                    "property_id": property_id,
                    "property_name": "Beach House Alpha",
                    "tenant_id": "tenant-a",
                    "timezone": "Europe/Paris",
                    "month": month,
                    "year": year,
                    "total": "2250.00",
                    "total_exact": "2250.000",
                    "total_cents": 225000,
                    "currency": "USD",
                    "count": 4,
                }
            return {
                "property_id": property_id,
                "property_name": "Mountain Lodge Beta",
                "tenant_id": "tenant-b",
                "timezone": "America/New_York",
                "month": month,
                "year": year,
                "total": "0.00",
                "total_exact": "0.00",
                "total_cents": 0,
                "currency": "USD",
                "count": 0,
            }

        async def run():
            with patch("app.services.cache.redis_client") as mock_redis, patch(
                "app.services.reservations.calculate_total_revenue", side_effect=fake_calc
            ):
                mock_redis.get = AsyncMock(side_effect=fake_get)
                mock_redis.setex = AsyncMock(side_effect=fake_setex)

                res_a = await get_revenue_summary("prop-001", "tenant-a")
                res_b = await get_revenue_summary("prop-001", "tenant-b")
                self.assertEqual(res_a["total"], "2250.00")
                self.assertEqual(res_b["total"], "0.00")
                self.assertEqual(len(store), 2)

        asyncio.run(run())

    def test_dashboard_endpoint_validation_401_403_404(self):
        client = TestClient(app)

        # Unauthenticated request must return 401
        unauth = client.get("/api/v1/dashboard/summary?property_id=prop-001")
        self.assertEqual(unauth.status_code, 401)

        from app.core.auth import authenticate_request

        # User with no tenant_id must fail closed with 403
        app.dependency_overrides[authenticate_request] = lambda: AuthenticatedUser(
            id="user-unknown",
            email="intruder@example.com",
            permissions=[],
            cities=[],
            is_admin=False,
            tenant_id=None,
        )
        try:
            forbidden = client.get("/api/v1/dashboard/summary?property_id=prop-001")
            self.assertEqual(forbidden.status_code, 403)
        finally:
            app.dependency_overrides.clear()

        # Authenticated as tenant-b
        app.dependency_overrides[authenticate_request] = lambda: AuthenticatedUser(
            id="user-ocean",
            email="ocean@propertyflow.com",
            permissions=[],
            cities=[],
            is_admin=False,
            tenant_id="tenant-b",
        )
        try:
            # Partial month/year must return 422
            bad_params = client.get("/api/v1/dashboard/summary?property_id=prop-001&month=3")
            self.assertEqual(bad_params.status_code, 422)

            # Accessing another tenant's property must return 404
            with patch(
                "app.api.v1.dashboard.get_revenue_summary",
                new=AsyncMock(side_effect=LookupError("Property 'prop-002' not found for tenant 'tenant-b'")),
            ):
                not_found = client.get("/api/v1/dashboard/summary?property_id=prop-002")
                self.assertEqual(not_found.status_code, 404)
        finally:
            app.dependency_overrides.clear()


@unittest.skipUnless(
    os.getenv("DATABASE_URL", "").startswith("postgresql"),
    "Live DB integration test requires PostgreSQL DATABASE_URL",
)
class TestLiveIntegrationTenantAndTimezone(unittest.TestCase):
    def test_e2e_client_a_march_vs_feb_and_client_b_isolation(self):
        with TestClient(app) as client:
            login_a = client.post(
                "/api/v1/auth/login",
                json={"email": "sunset@propertyflow.com", "password": "client_a_2024"},
            )
            self.assertEqual(login_a.status_code, 200)
            headers_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}

            login_b = client.post(
                "/api/v1/auth/login",
                json={"email": "ocean@propertyflow.com", "password": "client_b_2024"},
            )
            self.assertEqual(login_b.status_code, 200)
            headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

            # Client A prop-001 March 2024 includes res-tz-1 (2024-02-29 23:30 UTC == 2024-03-01 00:30 Europe/Paris)
            mar_a = client.get(
                "/api/v1/dashboard/summary?property_id=prop-001&month=3&year=2024",
                headers=headers_a,
            )
            self.assertEqual(mar_a.status_code, 200)
            self.assertEqual(mar_a.json()["total_revenue"], "2250.00")
            self.assertEqual(mar_a.json()["reservations_count"], 4)

            # Client A prop-001 February 2024 excludes res-tz-1
            feb_a = client.get(
                "/api/v1/dashboard/summary?property_id=prop-001&month=2&year=2024",
                headers=headers_a,
            )
            self.assertEqual(feb_a.status_code, 200)
            self.assertEqual(feb_a.json()["total_revenue"], "0.00")
            self.assertEqual(feb_a.json()["reservations_count"], 0)

            # Client B prop-001 (immediately after Client A cached prop-001) gets 0.00, no leak
            b_prop1 = client.get(
                "/api/v1/dashboard/summary?property_id=prop-001",
                headers=headers_b,
            )
            self.assertEqual(b_prop1.status_code, 200)
            self.assertEqual(b_prop1.json()["total_revenue"], "0.00")
            self.assertEqual(b_prop1.json()["reservations_count"], 0)
            self.assertEqual(b_prop1.json()["timezone"], "America/New_York")

            # Cross-tenant property access returns 404
            b_prop2 = client.get(
                "/api/v1/dashboard/summary?property_id=prop-002",
                headers=headers_b,
            )
            self.assertEqual(b_prop2.status_code, 404)


if __name__ == "__main__":
    unittest.main()
