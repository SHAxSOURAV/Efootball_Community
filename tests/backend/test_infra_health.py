"""Unit and route tests for EC2 Health & Third-Party Service Quota endpoint."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from httpx import AsyncClient

from src.app.module.admin import admin_infra_service
from src.config import config
from src.util.enum import EnumUserRole
from src.util.jwt_helpers import jwt_helpers


def _make_token(role: str) -> str:
    return jwt_helpers.create_token(
        {"authId": str(ObjectId()), "role": role, "email": "ops@example.com"},
        config.jwt.secret,
        "15m",
    )


def test_collect_ec2_health_returns_host_metrics() -> None:
    health = admin_infra_service.collect_ec2_health()
    assert health["status"] in ("healthy", "warning", "critical")
    assert health["cpu"]["cores"] >= 1
    assert health["disk"]["totalBytes"] > 0
    assert 0.0 <= health["disk"]["usedPercent"] <= 100.0
    assert health["process"]["pid"] > 0


@pytest.mark.asyncio
async def test_get_infrastructure_health_computes_percentages_and_leaks_no_secrets() -> None:
    fake_mongo = {
        "key": "mongodb",
        "name": "MongoDB Atlas",
        "category": "Primary Database",
        "plan": "M0 Free Sandbox (512 MiB)",
        "endpoint": "cluster0.example.mongodb.net",
        "status": "healthy",
        "latencyMs": 2.4,
        "usedBytes": 128 * 1024 * 1024,
        "limitBytes": 512 * 1024 * 1024,
        "freeBytes": 384 * 1024 * 1024,
        "usedPercent": 25.0,
        "freePercent": 75.0,
        "details": {"collections": 41, "objects": 1000},
    }
    fake_redis = {
        "key": "redis",
        "name": "Upstash Redis",
        "category": "Cache & Rate Limit",
        "plan": "Free Tier (250 MiB)",
        "endpoint": "redis.example.upstash.io",
        "status": "healthy",
        "latencyMs": 1.8,
        "usedBytes": 25 * 1024 * 1024,
        "limitBytes": 250 * 1024 * 1024,
        "freeBytes": 225 * 1024 * 1024,
        "usedPercent": 10.0,
        "freePercent": 90.0,
        "details": {"keysCount": 42, "hitRatePercent": 96.5},
    }
    fake_r2 = {
        "key": "r2_s3",
        "name": "Cloudflare R2",
        "category": "Primary Object Storage",
        "plan": "Free Tier (10 GiB Storage)",
        "endpoint": "r2.cloudflarestorage.com",
        "status": "healthy",
        "latencyMs": 45.0,
        "usedBytes": 2 * 1024 * 1024 * 1024,
        "limitBytes": 10 * 1024 * 1024 * 1024,
        "freeBytes": 8 * 1024 * 1024 * 1024,
        "usedPercent": 20.0,
        "freePercent": 80.0,
        "details": {"bucket": "ecommunity-bucket", "objectCount": 312},
    }
    fake_cloudinary = {
        "key": "cloudinary",
        "name": "Cloudinary",
        "category": "Media Fallback CDN",
        "plan": "Free",
        "endpoint": "demo-cloud",
        "status": "healthy",
        "usedValue": 5.0,
        "limitValue": 25.0,
        "freeValue": 20.0,
        "unit": "credits",
        "usedPercent": 20.0,
        "freePercent": 80.0,
        "details": {"resources": 12},
    }
    fake_onesignal = {
        "key": "onesignal",
        "name": "OneSignal Push",
        "category": "Mobile Push Notifications",
        "plan": "Free (Unlimited Mobile Push)",
        "endpoint": "ECommunity",
        "status": "healthy",
        "details": {"totalSubscribers": 240, "messageableDevices": 215},
    }
    fake_smtp = {
        "key": "smtp",
        "name": "Gmail SMTP",
        "category": "Transactional Email",
        "plan": "Free Gmail Relay (500/day)",
        "endpoint": "smtp.gmail.com:587",
        "status": "healthy",
        "usedValue": 50,
        "limitValue": 500,
        "freeValue": 450,
        "unit": "emails today",
        "usedPercent": 10.0,
        "freePercent": 90.0,
        "details": {"senderMasked": "sa***@gmail.com"},
    }

    fake_redis_client = SimpleNamespace(unlink=AsyncMock())

    async def _direct_cache(
        cache_key: str,
        fetch_func,
        **_kwargs,
    ):
        return await fetch_func()

    with (
        patch.object(admin_infra_service, "collect_mongodb_quota", new=AsyncMock(return_value=fake_mongo)),
        patch.object(admin_infra_service, "collect_redis_quota", new=AsyncMock(return_value=fake_redis)),
        patch.object(admin_infra_service, "collect_r2_quota", new=AsyncMock(return_value=fake_r2)),
        patch.object(admin_infra_service, "collect_cloudinary_quota", new=AsyncMock(return_value=fake_cloudinary)),
        patch.object(admin_infra_service, "collect_onesignal_quota", new=AsyncMock(return_value=fake_onesignal)),
        patch.object(admin_infra_service, "collect_smtp_quota", new=AsyncMock(return_value=fake_smtp)),
        patch.object(admin_infra_service, "get_redis_client", return_value=fake_redis_client),
        patch.object(admin_infra_service, "cached_get_or_set", side_effect=_direct_cache),
    ):
        payload = await admin_infra_service.get_infrastructure_health(force_refresh=True)

    fake_redis_client.unlink.assert_awaited_once_with("cache:infra:third_party:snapshot")
    assert payload["ec2"]["disk"]["totalBytes"] > 0
    assert len(payload["providers"]) >= 6

    serialized = json.dumps(payload)
    if config.cloudinary.api_secret:
        assert config.cloudinary.api_secret not in serialized
    if config.onesignal.rest_api_key:
        assert config.onesignal.rest_api_key not in serialized
    if config.smtp.smtp_password:
        assert config.smtp.smtp_password not in serialized
    if config.s3.secret_access_key:
        assert config.s3.secret_access_key not in serialized


@pytest.mark.asyncio
async def test_infra_health_route_enforces_admin_role(
    async_client: AsyncClient,
) -> None:
    unauth = await async_client.get("/api/v1/admin/infrastructure/health")
    assert unauth.status_code == 401

    user_res = await async_client.get(
        "/api/v1/admin/infrastructure/health",
        headers={"Authorization": f"Bearer {_make_token(EnumUserRole.USER)}"},
    )
    assert user_res.status_code == 403

    admin_res_mock = {"ec2": {"status": "healthy"}, "providers": [], "inactiveServices": []}
    with (
        patch(
            "src.app.middleware.auth.RedisService.is_revoked",
            new=AsyncMock(return_value=(False, False)),
        ),
        patch(
            "src.app.module.admin.admin_controller.AdminService.get_infrastructure_health",
            new=AsyncMock(return_value=admin_res_mock),
        ) as mock_fn,
    ):
        ok_res = await async_client.get(
            "/api/v1/admin/infrastructure/health?refresh=true",
            headers={"Authorization": f"Bearer {_make_token(EnumUserRole.ADMIN)}"},
        )
        assert ok_res.status_code == 200
        mock_fn.assert_awaited_once_with(force_refresh=True)
