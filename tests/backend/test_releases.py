from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.release import release_service
from src.app.module.release.release_validation import (
    CreateReleaseSchema,
    CreateUploadUrlSchema,
)
from src.error.api_error import ApiError


def test_release_validation_rejects_bad_object_key_and_sha256() -> None:
    """Rejects path traversal in objectKey and malformed sha256 digests."""
    with pytest.raises(ValidationError):
        CreateReleaseSchema.model_validate(
            {
                "body": {
                    "platform": "android",
                    "versionCode": 2,
                    "versionName": "1.1.0",
                    "objectKey": "../evil/app.apk",
                    "sha256": "a" * 64,
                    "fileSize": 1024,
                    "changelog": "Bug fixes",
                }
            }
        )

    with pytest.raises(ValidationError):
        CreateReleaseSchema.model_validate(
            {
                "body": {
                    "platform": "android",
                    "versionCode": 2,
                    "versionName": "1.1.0",
                    "objectKey": "releases/android/app.apk",
                    "sha256": "not-a-sha",
                    "fileSize": 1024,
                    "changelog": "Bug fixes",
                }
            }
        )

    parsed = CreateUploadUrlSchema.model_validate(
        {
            "body": {
                "platform": "android",
                "versionCode": 12,
                "versionName": "1.2.0",
                "fileName": "app.apk",
                "fileSize": 45_000_000,
            }
        }
    )
    assert parsed.body.versionCode == 12
    assert parsed.body.versionName == "1.2.0"


@pytest.mark.asyncio
async def test_create_upload_url_rejects_duplicate_version_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prevents generating an upload URL if platform+versionCode already exists."""
    fake_col = MagicMock()
    fake_col.find_one = AsyncMock(return_value={"_id": "existing_id"})
    monkeypatch.setattr(
        release_service.AppRelease,
        "get_pymongo_collection",
        staticmethod(lambda: fake_col),
    )

    with pytest.raises(ApiError) as exc_info:
        await release_service.create_upload_url(
            {
                "platform": "android",
                "versionCode": 12,
                "versionName": "1.2.0",
                "fileName": "app.apk",
                "fileSize": 1024,
                "contentType": "application/vnd.android.package-archive",
            }
        )

    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_get_latest_app_version_uses_presigned_fallback_when_public_url_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Returns update metadata, changelog, and presigned download URL when S3_PUBLIC_URL is unset."""
    sample_release = {
        "id": "rel_12",
        "platform": "android",
        "versionCode": 12,
        "versionName": "1.2.0",
        "objectKey": "releases/android/v1.2.0-b12.apk",
        "downloadUrl": "https://r2.internal/bucket/releases/android/v1.2.0-b12.apk",
        "fileSize": 52_428_800,
        "sha256": "b" * 64,
        "changelog": "Faster match lobby\nFixed login activation",
        "forceUpdate": True,
        "releasedAt": datetime.now(UTC).isoformat(),
    }

    async def fake_cached_get_or_set(**kwargs: object) -> dict[str, object]:
        return sample_release

    monkeypatch.setattr(release_service, "cached_get_or_set", fake_cached_get_or_set)
    monkeypatch.setattr(release_service, "is_s3_configured", lambda: True)
    monkeypatch.setattr(
        release_service,
        "generate_presigned_download_url",
        AsyncMock(return_value="https://signed.r2.example/app.apk?sig=123"),
    )
    monkeypatch.setattr(
        release_service,
        "config",
        SimpleNamespace(s3=SimpleNamespace(public_url=None)),
    )

    outdated = await release_service.get_latest_app_version("android", 10)
    assert outdated["hasUpdate"] is True
    assert outdated["forceUpdate"] is True
    assert outdated["latest"]["downloadUrl"] == "https://signed.r2.example/app.apk?sig=123"
    assert "Faster match lobby" in outdated["latest"]["changelog"]

    current = await release_service.get_latest_app_version("android", 12)
    assert current["hasUpdate"] is False
    assert current["forceUpdate"] is False


@pytest.mark.asyncio
async def test_admin_release_routes_require_auth(async_client: AsyncClient) -> None:
    """Admin release endpoints reject unauthenticated requests while app-version is public."""
    admin_res = await async_client.get("/api/v1/admin/releases/")
    assert admin_res.status_code == 401

    upload_res = await async_client.post(
        "/api/v1/admin/releases/upload-url",
        json={
            "platform": "android",
            "versionCode": 2,
            "versionName": "1.1.0",
            "fileSize": 1000,
        },
    )
    assert upload_res.status_code == 401


@pytest.mark.asyncio
async def test_intermediate_force_update_blocks_older_builds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Builds older than an intermediate active forced release still receive forceUpdate=True."""
    sample_release = {
        "id": "rel_3",
        "platform": "android",
        "versionCode": 3,
        "versionName": "1.2.0",
        "objectKey": "releases/android/v1.2.0-b3.apk",
        "downloadUrl": "https://cdn.example/releases/android/v1.2.0-b3.apk",
        "fileSize": 1024,
        "sha256": "c" * 64,
        "changelog": "Minor polish",
        "forceUpdate": False,
        "minRequiredVersionCode": 2,
        "releasedAt": datetime.now(UTC).isoformat(),
    }

    async def fake_cached_get_or_set(**kwargs: object) -> dict[str, object]:
        return sample_release

    monkeypatch.setattr(release_service, "cached_get_or_set", fake_cached_get_or_set)
    monkeypatch.setattr(
        release_service,
        "config",
        SimpleNamespace(s3=SimpleNamespace(public_url="https://cdn.example")),
    )

    old_build = await release_service.get_latest_app_version("android", 1)
    assert old_build["hasUpdate"] is True
    assert old_build["forceUpdate"] is True

    post_forced_build = await release_service.get_latest_app_version("android", 2)
    assert post_forced_build["hasUpdate"] is True
    assert post_forced_build["forceUpdate"] is False


@pytest.mark.asyncio
async def test_cached_get_or_set_awaits_lambda_coroutine_and_app_version_cache_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cache misses with coroutine-returning lambdas must await cleanly without 400 TypeError."""
    from contextlib import asynccontextmanager

    from src.util.cache_helpers import cached_get_or_set

    @asynccontextmanager
    async def _no_lock(*_args: object, **_kwargs: object):
        yield True

    monkeypatch.setattr("src.util.cache_helpers.get_redis_client", lambda: None)
    monkeypatch.setattr("src.util.cache_helpers.distributed_lock", _no_lock)

    async def _sample_async(val: str) -> dict[str, str]:
        return {"ok": val}

    resolved = await cached_get_or_set(
        cache_key="test:lambda_coro",
        fetch_func=lambda: _sample_async("awaited"),
    )
    assert resolved == {"ok": "awaited"}

    sample_release = {
        "id": "rel_4",
        "platform": "android",
        "versionCode": 5,
        "versionName": "1.3.0",
        "objectKey": "releases/android/v1.3.0-b5.apk",
        "downloadUrl": "https://cdn.example/releases/android/v1.3.0-b5.apk",
        "fileSize": 2048,
        "sha256": "d" * 64,
        "changelog": "Fix",
        "forceUpdate": False,
        "minRequiredVersionCode": None,
        "releasedAt": datetime.now(UTC).isoformat(),
    }

    async def fake_fetch(platform: str) -> dict[str, object]:
        assert platform == "android"
        return sample_release

    monkeypatch.setattr(release_service, "_fetch_latest_active_release", fake_fetch)
    monkeypatch.setattr(
        release_service,
        "config",
        SimpleNamespace(s3=SimpleNamespace(public_url="https://cdn.example")),
    )

    res = await release_service.get_latest_app_version("android", 4)
    assert res["hasUpdate"] is True
    assert res["latest"]["versionCode"] == 5

