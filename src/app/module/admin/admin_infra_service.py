"""EC2 Host Health & Third-Party Service Quota Monitoring Service."""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from src.app.module.auth.auth_model import Auth
from src.config import config
from src.connection.connect_redis import get_redis_client
from src.util.cache_helpers import cached_get_or_set
from src.util.cloudinary import is_cloudinary_configured
from src.util.logger import error_logger
from src.util.s3 import _s3_client_kwargs, get_s3_session, is_s3_configured
from src.util.send_email import smtp_daily_counter_key

_INFRA_CACHE_KEY = "infra:third_party:snapshot"
_INFRA_CACHE_TTL_SECONDS = 300

_MONGO_FREE_BYTES = 512 * 1024 * 1024
_REDIS_FREE_BYTES = 250 * 1024 * 1024
_REDIS_FREE_MONTHLY_CMDS = 500_000
_R2_FREE_STORAGE_BYTES = 10 * 1024 * 1024 * 1024
_SMTP_GMAIL_DAILY_LIMIT = 500


def _pct(used: float, limit: float) -> float:
    if limit <= 0:
        return 0.0
    return round(min(100.0, max(0.0, (used / limit) * 100.0)), 2)


def _health_tier(used_percent: float) -> str:
    if used_percent >= 90.0:
        return "critical"
    if used_percent >= 75.0:
        return "warning"
    return "healthy"


def _mask_email(email: str | None) -> str:
    raw = (email or "").strip()
    if "@" not in raw:
        return "Not set"
    local, domain = raw.split("@", 1)
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


def _read_linux_meminfo() -> dict[str, int] | None:
    meminfo_path = Path("/proc/meminfo")
    if not meminfo_path.is_file():
        return None
    values: dict[str, int] = {}
    for line in meminfo_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if parts and parts[0].isdigit():
            # /proc/meminfo reports kB
            values[key] = int(parts[0]) * 1024
    return values


def _read_process_rss_bytes() -> int:
    status_path = Path("/proc/self/status")
    if not status_path.is_file():
        return 0
    for line in status_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("VmRSS:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1]) * 1024
    return 0


def _read_system_uptime_seconds() -> int | None:
    uptime_path = Path("/proc/uptime")
    if not uptime_path.is_file():
        return None
    raw = uptime_path.read_text(encoding="utf-8", errors="ignore").strip().split()
    if raw:
        try:
            return int(float(raw[0]))
        except ValueError:
            return None
    return None


def collect_ec2_health() -> dict[str, Any]:
    """Reads live host CPU load, RAM, swap, root EBS disk, and backend process metrics."""
    cpu_count = max(1, os.cpu_count() or 1)
    if hasattr(os, "getloadavg"):
        load_1m, load_5m, load_15m = os.getloadavg()
        cpu_used_pct = _pct(load_1m, float(cpu_count))
    else:
        load_1m = load_5m = load_15m = 0.0
        cpu_used_pct = 0.0

    meminfo = _read_linux_meminfo()
    if meminfo:
        ram_total = meminfo.get("MemTotal", 0)
        ram_avail = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        ram_used = max(0, ram_total - ram_avail)
        swap_total = meminfo.get("SwapTotal", 0)
        swap_free = meminfo.get("SwapFree", 0)
        swap_used = max(0, swap_total - swap_free)
    else:
        ram_total = ram_used = ram_avail = 0
        swap_total = swap_used = swap_free = 0

    disk_root = Path("/")
    disk = shutil.disk_usage(disk_root)
    disk_used_pct = _pct(float(disk.used), float(disk.total))
    ram_used_pct = _pct(float(ram_used), float(ram_total))
    swap_used_pct = _pct(float(swap_used), float(swap_total))

    overall_max = max(cpu_used_pct, ram_used_pct, disk_used_pct)
    return {
        "status": _health_tier(overall_max),
        "hostname": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "environment": config.env,
        "uptimeSeconds": _read_system_uptime_seconds(),
        "cpu": {
            "cores": cpu_count,
            "load1m": round(load_1m, 2),
            "load5m": round(load_5m, 2),
            "load15m": round(load_15m, 2),
            "usedPercent": cpu_used_pct,
            "freePercent": round(100.0 - cpu_used_pct, 2),
        },
        "memory": {
            "totalBytes": ram_total,
            "usedBytes": ram_used,
            "availableBytes": ram_avail,
            "usedPercent": ram_used_pct,
            "freePercent": round(100.0 - ram_used_pct, 2),
        },
        "swap": {
            "totalBytes": swap_total,
            "usedBytes": swap_used,
            "freeBytes": swap_free,
            "usedPercent": swap_used_pct,
        },
        "disk": {
            "mount": "/",
            "totalBytes": disk.total,
            "usedBytes": disk.used,
            "freeBytes": disk.free,
            "usedPercent": disk_used_pct,
            "freePercent": round(100.0 - disk_used_pct, 2),
        },
        "process": {
            "pid": os.getpid(),
            "rssBytes": _read_process_rss_bytes(),
        },
        "checkedAt": datetime.now(UTC).isoformat(),
    }


async def collect_mongodb_quota() -> dict[str, Any]:
    host = urlparse(config.database_url).hostname or "mongodb"
    try:
        db = Auth.get_pymongo_collection().database
        t0 = time.perf_counter()
        await db.command("ping")
        stats: dict[str, Any] = await db.command("dbStats", scale=1)
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        data_bytes = int(stats.get("dataSize") or 0)
        storage_bytes = int(stats.get("storageSize") or 0)
        index_bytes = int(stats.get("indexSize") or 0)
        # Atlas M0 free tier counts data + index logical/allocated footprint up to 512 MiB
        used_bytes = max(storage_bytes + index_bytes, data_bytes + index_bytes)
        used_pct = _pct(float(used_bytes), float(_MONGO_FREE_BYTES))
        free_bytes = max(0, _MONGO_FREE_BYTES - used_bytes)

        return {
            "key": "mongodb",
            "name": "MongoDB Atlas",
            "category": "Primary Database",
            "plan": "M0 Free Sandbox (512 MiB)",
            "endpoint": host,
            "status": _health_tier(used_pct),
            "latencyMs": latency_ms,
            "usedBytes": used_bytes,
            "limitBytes": _MONGO_FREE_BYTES,
            "freeBytes": free_bytes,
            "usedPercent": used_pct,
            "freePercent": round(100.0 - used_pct, 2),
            "details": {
                "database": str(db.name),
                "collections": int(stats.get("collections") or 0),
                "objects": int(stats.get("objects") or 0),
                "indexes": int(stats.get("indexes") or 0),
                "dataBytes": data_bytes,
                "storageBytes": storage_bytes,
                "indexBytes": index_bytes,
            },
        }
    except Exception as exc:
        error_logger.error(f"Infra MongoDB check failed: {exc}")
        return {
            "key": "mongodb",
            "name": "MongoDB Atlas",
            "category": "Primary Database",
            "plan": "M0 Free Sandbox (512 MiB)",
            "endpoint": host,
            "status": "error",
            "error": str(exc),
        }


async def collect_redis_quota() -> dict[str, Any]:
    host = urlparse(config.redis.url).hostname or "redis"
    client = get_redis_client()
    if client is None:
        return {
            "key": "redis",
            "name": "Upstash Redis",
            "category": "Cache & Rate Limit",
            "plan": "Free Tier (250 MiB / 500k cmds)",
            "endpoint": host,
            "status": "error",
            "error": "Redis client unavailable",
        }
    try:
        t0 = time.perf_counter()
        _, mem_info, stats_info, keys_count = await asyncio.gather(
            client.ping(),
            client.info("memory"),
            client.info("stats"),
            client.dbsize(),
        )
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        used_bytes = int(mem_info.get("used_memory") or 0)
        max_mem = int(mem_info.get("maxmemory") or 0)
        limit_bytes = max_mem if max_mem > 0 else _REDIS_FREE_BYTES
        used_pct = _pct(float(used_bytes), float(limit_bytes))
        free_bytes = max(0, limit_bytes - used_bytes)

        hits = int(stats_info.get("keyspace_hits") or 0)
        misses = int(stats_info.get("keyspace_misses") or 0)
        hit_rate = _pct(float(hits), float(hits + misses)) if (hits + misses) > 0 else 100.0
        total_cmds = int(stats_info.get("total_commands_processed") or 0)

        return {
            "key": "redis",
            "name": "Upstash Redis",
            "category": "Cache & Rate Limit",
            "plan": "Free Tier (250 MiB)",
            "endpoint": host,
            "status": _health_tier(used_pct),
            "latencyMs": latency_ms,
            "usedBytes": used_bytes,
            "limitBytes": limit_bytes,
            "freeBytes": free_bytes,
            "usedPercent": used_pct,
            "freePercent": round(100.0 - used_pct, 2),
            "details": {
                "keysCount": int(keys_count or 0),
                "totalCommandsProcessed": total_cmds,
                "freeMonthlyCmdLimit": _REDIS_FREE_MONTHLY_CMDS,
                "hitRatePercent": hit_rate,
            },
        }
    except Exception as exc:
        error_logger.error(f"Infra Redis check failed: {exc}")
        return {
            "key": "redis",
            "name": "Upstash Redis",
            "category": "Cache & Rate Limit",
            "plan": "Free Tier (250 MiB)",
            "endpoint": host,
            "status": "error",
            "error": str(exc),
        }


async def collect_r2_quota() -> dict[str, Any]:
    endpoint_host = (
        urlparse(config.s3.endpoint_url).hostname if config.s3.endpoint_url else "aws-s3"
    )
    if not is_s3_configured():
        return {
            "key": "r2_s3",
            "name": "Cloudflare R2",
            "category": "Primary Object Storage",
            "plan": "Free Tier (10 GiB)",
            "endpoint": endpoint_host or "",
            "status": "disabled",
        }
    try:
        t0 = time.perf_counter()
        session = get_s3_session()
        total_bytes = 0
        object_count = 0
        truncated = False
        pages = 0
        max_pages = 20

        async with session.client("s3", **_s3_client_kwargs()) as client:
            paginator = client.get_paginator("list_objects_v2")
            async for page in paginator.paginate(
                Bucket=config.s3.bucket_name,
                PaginationConfig={"PageSize": 1000},
            ):
                pages += 1
                for obj in page.get("Contents") or []:
                    total_bytes += int(obj.get("Size") or 0)
                    object_count += 1
                if pages >= max_pages and page.get("IsTruncated"):
                    truncated = True
                    break

        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        used_pct = _pct(float(total_bytes), float(_R2_FREE_STORAGE_BYTES))
        free_bytes = max(0, _R2_FREE_STORAGE_BYTES - total_bytes)

        return {
            "key": "r2_s3",
            "name": "Cloudflare R2",
            "category": "Primary Object Storage",
            "plan": "Free Tier (10 GiB Storage)",
            "endpoint": endpoint_host or "r2",
            "status": _health_tier(used_pct),
            "latencyMs": latency_ms,
            "usedBytes": total_bytes,
            "limitBytes": _R2_FREE_STORAGE_BYTES,
            "freeBytes": free_bytes,
            "usedPercent": used_pct,
            "freePercent": round(100.0 - used_pct, 2),
            "details": {
                "bucket": config.s3.bucket_name,
                "objectCount": object_count,
                "truncated": truncated,
                "tempRetentionDays": config.s3.retention.temp_days,
                "chatRetentionDays": config.s3.retention.chat_days,
                "documentRetentionDays": config.s3.retention.document_days,
            },
        }
    except Exception as exc:
        error_logger.error(f"Infra R2 check failed: {exc}")
        return {
            "key": "r2_s3",
            "name": "Cloudflare R2",
            "category": "Primary Object Storage",
            "plan": "Free Tier (10 GiB Storage)",
            "endpoint": endpoint_host or "r2",
            "status": "error",
            "error": str(exc),
        }


async def collect_cloudinary_quota() -> dict[str, Any]:
    if not is_cloudinary_configured():
        return {
            "key": "cloudinary",
            "name": "Cloudinary",
            "category": "Media Fallback CDN",
            "plan": "Not configured",
            "status": "disabled",
        }
    cloud_name = str(config.cloudinary.cloud_name)
    api_key = str(config.cloudinary.api_key)
    api_secret = str(config.cloudinary.api_secret)
    url = f"https://api.cloudinary.com/v1_1/{cloud_name}/usage"
    try:
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(url, auth=(api_key, api_secret))
            resp.raise_for_status()
            data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        credits = data.get("credits") or {}
        used_credits = float(credits.get("usage") or 0.0)
        limit_credits = float(credits.get("limit") or 25.0)
        raw_pct = credits.get("used_percent")
        used_pct = (
            round(float(raw_pct), 2)
            if raw_pct is not None
            else _pct(used_credits, limit_credits)
        )
        free_credits = round(max(0.0, limit_credits - used_credits), 3)

        storage = data.get("storage") or {}
        bandwidth = data.get("bandwidth") or {}
        transformations = data.get("transformations") or {}

        return {
            "key": "cloudinary",
            "name": "Cloudinary",
            "category": "Media Fallback CDN",
            "plan": str(data.get("plan") or "Free"),
            "endpoint": cloud_name,
            "status": _health_tier(used_pct),
            "latencyMs": latency_ms,
            "usedValue": round(used_credits, 3),
            "limitValue": round(limit_credits, 3),
            "freeValue": free_credits,
            "unit": "credits",
            "usedPercent": used_pct,
            "freePercent": round(max(0.0, 100.0 - used_pct), 2),
            "details": {
                "lastUpdated": data.get("last_updated"),
                "storageUsedBytes": int(storage.get("usage") or 0),
                "bandwidthUsedBytes": int(bandwidth.get("usage") or 0),
                "transformations": int(transformations.get("usage") or 0),
                "resources": int(data.get("resources") or 0),
                "derivedResources": int(data.get("derived_resources") or 0),
            },
        }
    except Exception as exc:
        error_logger.error(f"Infra Cloudinary check failed: {exc}")
        return {
            "key": "cloudinary",
            "name": "Cloudinary",
            "category": "Media Fallback CDN",
            "plan": "Admin Usage API",
            "endpoint": cloud_name,
            "status": "error",
            "error": str(exc),
        }


async def collect_onesignal_quota() -> dict[str, Any]:
    app_id = (config.onesignal.app_id or "").strip()
    rest_key = (config.onesignal.rest_api_key or "").strip()
    if not app_id or not rest_key:
        return {
            "key": "onesignal",
            "name": "OneSignal Push",
            "category": "Mobile Push Notifications",
            "plan": "Not configured",
            "status": "disabled",
        }
    url = f"https://api.onesignal.com/apps/{app_id}"
    try:
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(
                url,
                headers={
                    "Authorization": f"Key {rest_key}",
                    "Accept": "application/json",
                },
            )
            resp.raise_for_status()
            data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        players = int(data.get("players") or 0)
        messageable = int(data.get("messageable_players") or 0)

        return {
            "key": "onesignal",
            "name": "OneSignal Push",
            "category": "Mobile Push Notifications",
            "plan": "Free (Unlimited Mobile Push)",
            "endpoint": str(data.get("name") or f"...{app_id[-8:]}"),
            "status": "healthy",
            "latencyMs": latency_ms,
            "details": {
                "totalSubscribers": players,
                "messageableDevices": messageable,
                "retentionDays": config.notification.retention_days,
            },
        }
    except Exception as exc:
        error_logger.error(f"Infra OneSignal check failed: {exc}")
        return {
            "key": "onesignal",
            "name": "OneSignal Push",
            "category": "Mobile Push Notifications",
            "plan": "Free (Unlimited Mobile Push)",
            "endpoint": f"...{app_id[-8:]}",
            "status": "error",
            "error": str(exc),
        }


async def collect_smtp_quota() -> dict[str, Any]:
    host = (config.smtp.smtp_host or "").strip()
    sender = config.smtp.smtp_mail
    configured = bool(host and sender and config.smtp.smtp_password)
    if not configured:
        return {
            "key": "smtp",
            "name": "Gmail SMTP",
            "category": "Transactional Email",
            "plan": "Not configured",
            "status": "disabled",
        }

    sent_today = 0
    client = get_redis_client()
    if client is not None:
        try:
            raw = await client.get(smtp_daily_counter_key())
            if raw is not None:
                sent_today = int(raw)
        except Exception:
            sent_today = 0

    used_pct = _pct(float(sent_today), float(_SMTP_GMAIL_DAILY_LIMIT))
    remaining = max(0, _SMTP_GMAIL_DAILY_LIMIT - sent_today)
    return {
        "key": "smtp",
        "name": "Gmail SMTP",
        "category": "Transactional Email",
        "plan": "Free Gmail Relay (500/day)",
        "endpoint": f"{host}:{config.smtp.smtp_port or 587}",
        "status": _health_tier(used_pct),
        "usedValue": sent_today,
        "limitValue": _SMTP_GMAIL_DAILY_LIMIT,
        "freeValue": remaining,
        "unit": "emails today",
        "usedPercent": used_pct,
        "freePercent": round(100.0 - used_pct, 2),
        "details": {
            "senderMasked": _mask_email(sender),
            "port": config.smtp.smtp_port or 587,
        },
    }


def collect_google_oauth_status() -> dict[str, Any]:
    client_id = (config.oauth.google_client_id or "").strip()
    if not client_id:
        return {
            "key": "google_oauth",
            "name": "Google OAuth",
            "category": "Federated Sign-In",
            "plan": "Not configured",
            "status": "disabled",
        }
    suffix = client_id[-24:] if len(client_id) > 24 else client_id
    return {
        "key": "google_oauth",
        "name": "Google OAuth",
        "category": "Federated Sign-In",
        "plan": "Free (Unlimited Auth)",
        "endpoint": f"...{suffix}",
        "status": "healthy",
        "details": {
            "note": "Configured in backend .env; zero usage fees",
        },
    }


def collect_inactive_integrations() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not (config.oauth.apple_client_id or "").strip():
        items.append({"key": "apple_auth", "name": "Apple Sign-In", "category": "OAuth", "reason": "APPLE_CLIENT_ID empty"})
    if not (config.stripe.stripe_secret_key or "").strip():
        items.append({"key": "stripe", "name": "Stripe Payments", "category": "Payments", "reason": "STRIPE_SECRET_KEY empty"})
    if not config.revenuecat.enabled:
        items.append({"key": "revenuecat", "name": "RevenueCat IAP", "category": "Subscriptions", "reason": "REVENUECAT_ENABLED=false"})
    if not (config.sentry_dsn or "").strip():
        items.append({"key": "sentry", "name": "Sentry APM", "category": "Error Tracking", "reason": "SENTRY_DSN empty"})
    if not config.typesense.enabled:
        items.append({"key": "typesense", "name": "Typesense Search", "category": "Search Engine", "reason": "TYPESENSE_ENABLED=false (using MongoDB fallback)"})
    return items


async def _build_third_party_snapshot() -> dict[str, Any]:
    mongo, redis, r2, cloudinary, onesignal, smtp = await asyncio.gather(
        collect_mongodb_quota(),
        collect_redis_quota(),
        collect_r2_quota(),
        collect_cloudinary_quota(),
        collect_onesignal_quota(),
        collect_smtp_quota(),
    )
    google_oauth = collect_google_oauth_status()
    all_providers = [mongo, redis, r2, cloudinary, onesignal, smtp, google_oauth]
    active_providers = [p for p in all_providers if p.get("status") != "disabled"]
    inactive_services = collect_inactive_integrations()

    return {
        "providers": active_providers,
        "inactiveServices": inactive_services,
        "cacheTtlSeconds": _INFRA_CACHE_TTL_SECONDS,
        "cachedAt": datetime.now(UTC).isoformat(),
    }


async def get_infrastructure_health(force_refresh: bool = False) -> dict[str, Any]:
    """Returns live EC2 health alongside cached/refreshed third-party service quotas."""
    if force_refresh:
        client = get_redis_client()
        if client is not None:
            try:
                await client.unlink(f"cache:{_INFRA_CACHE_KEY}")
            except Exception:
                pass

    ec2_health, snapshot = await asyncio.gather(
        asyncio.to_thread(collect_ec2_health),
        cached_get_or_set(
            cache_key=_INFRA_CACHE_KEY,
            fetch_func=_build_third_party_snapshot,
            base_ttl_seconds=_INFRA_CACHE_TTL_SECONDS,
            cache_null=False,
        ),
    )

    return {
        "ec2": ec2_health,
        "providers": snapshot.get("providers", []),
        "inactiveServices": snapshot.get("inactiveServices", []),
        "cacheTtlSeconds": snapshot.get("cacheTtlSeconds", _INFRA_CACHE_TTL_SECONDS),
        "cachedAt": snapshot.get("cachedAt"),
    }
