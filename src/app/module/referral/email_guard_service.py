"""Disposable Email Blocker, Gmail Canonicalizer & Async DNS MX Verification."""

import json
from typing import Any

import dns.asyncresolver
import dns.exception
import dns.resolver
from beanie.exceptions import CollectionWasNotInitialized

from src.app.module.referral.referral_model import DisposableEmailDomain
from src.connection.connect_redis import get_redis_client
from src.error.api_error import ApiError
from src.util.http_status import status
from src.util.logger import logger
from src.util.text_validators import canonicalize_email

BUILTIN_DISPOSABLE_DOMAINS: frozenset[str] = frozenset(
    {
        "10minutemail.com",
        "10minutemail.net",
        "20minutemail.com",
        "anonbox.net",
        "binkmail.com",
        "burnermail.io",
        "byom.de",
        "crazymailing.com",
        "deadaddress.com",
        "discard.email",
        "discardmail.com",
        "disposablemail.com",
        "dispostable.com",
        "dodgeit.com",
        "dodgit.com",
        "dropmail.me",
        "e4ward.com",
        "emailondeck.com",
        "emailtemporanea.com",
        "fakeinbox.com",
        "filzmail.com",
        "getairmail.com",
        "getnada.com",
        "grr.la",
        "guerrillamail.biz",
        "guerrillamail.com",
        "guerrillamail.de",
        "guerrillamail.info",
        "guerrillamail.net",
        "guerrillamail.org",
        "guerrillamailblock.com",
        "harakirimail.com",
        "incognitomail.org",
        "inboxalias.com",
        "inboxbear.com",
        "inboxkitten.com",
        "jetable.org",
        "junkmail.com",
        "kasmail.com",
        "klassmaster.com",
        "mail-temporaire.fr",
        "mailcatch.com",
        "maildrop.cc",
        "mailinator.com",
        "mailinator.net",
        "mailinator2.com",
        "mailmetrash.com",
        "mailnesia.com",
        "mailnull.com",
        "mailsac.com",
        "mintemail.com",
        "moakt.com",
        "mohmal.com",
        "mytemp.email",
        "nada.email",
        "nervmich.net",
        "nospamfor.us",
        "nowmymail.com",
        "pokemail.net",
        "proxymail.eu",
        "rcpt.at",
        "sharklasers.com",
        "shitmail.me",
        "spam4.me",
        "spambox.us",
        "spamfree24.org",
        "spamgourmet.com",
        "spamhole.com",
        "spamify.com",
        "temp-mail.io",
        "temp-mail.org",
        "tempail.com",
        "tempemail.co",
        "tempinbox.com",
        "tempmail.com",
        "tempmail.de",
        "tempmail.net",
        "tempmailaddress.com",
        "tempr.email",
        "throwawayemailaddress.com",
        "throwawaymail.com",
        "trashmail.at",
        "trashmail.com",
        "trashmail.de",
        "trashmail.me",
        "trashmail.net",
        "trashymail.com",
        "wegwerfmail.de",
        "yopmail.com",
        "yopmail.fr",
        "yopmail.net",
    }
)

_BLOCKLIST_CACHE_KEY = "cache:disposable_domains:blocked"
_MX_CACHE_PREFIX = "cache:dns_mx_ok:"


async def get_admin_blocked_domains() -> set[str]:
    client = get_redis_client()
    if client is not None:
        try:
            raw = await client.get(_BLOCKLIST_CACHE_KEY)
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return {str(d).lower() for d in parsed}
        except Exception:
            pass

    try:
        rows = (
            await DisposableEmailDomain.get_pymongo_collection()
            .find({"isBlocked": True}, {"domain": 1})
            .to_list(length=5000)
        )
    except CollectionWasNotInitialized:
        return set()
    domains = {str(r["domain"]).strip().lower() for r in rows if r.get("domain")}
    if client is not None:
        try:
            payload = json.dumps(sorted(domains))
            await client.set(_BLOCKLIST_CACHE_KEY, payload, ex=300)
        except Exception:
            pass
    return domains


async def invalidate_blocked_domains_cache() -> None:
    client = get_redis_client()
    if client is not None:
        try:
            await client.unlink(_BLOCKLIST_CACHE_KEY)
        except Exception:
            pass


def _matches_domain_or_subdomain(domain: str, blockset: set[str] | frozenset[str]) -> bool:
    if domain in blockset:
        return True
    parts = domain.split(".")
    for i in range(1, len(parts) - 1):
        parent = ".".join(parts[i:])
        if parent in blockset:
            return True
    return False


async def verify_domain_has_mx(domain: str) -> bool:
    """Checks via async dnspython whether `domain` has a valid non-null MX (or fallback A) record."""
    client = get_redis_client()
    cache_key = f"{_MX_CACHE_PREFIX}{domain}"
    if client is not None:
        try:
            cached = await client.get(cache_key)
            if cached == "1":
                return True
            if cached == "0":
                return False
        except Exception:
            pass

    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 2.5
    resolver.timeout = 2.0

    is_valid = True
    try:
        answers = await resolver.resolve(domain, "MX")
        exchanges = [str(getattr(r, "exchange", "")).strip(".") for r in answers]
        # RFC 7505 Null MX ("0 .") means domain explicitly accepts no mail
        if not exchanges or all(ex == "" for ex in exchanges):
            is_valid = False
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        # Fallback to A record only if NoAnswer on MX; NXDOMAIN definitely invalid
        try:
            await resolver.resolve(domain, "A")
            is_valid = True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            is_valid = False
        except dns.exception.DNSException:
            is_valid = True
    except (dns.resolver.LifetimeTimeout, dns.resolver.NoNameservers, dns.exception.DNSException) as exc:
        # Fail-open on transient DNS/network outage so valid signups are not blocked
        logger.warning(f"DNS MX check skipped for {domain}: {type(exc).__name__}")
        return True

    if client is not None:
        try:
            await client.set(cache_key, "1" if is_valid else "0", ex=86400)
        except Exception:
            pass
    return is_valid


async def validate_signup_email_guard(email: str) -> str:
    """Validates email against disposable domains & MX records; returns canonical email."""
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        raise ApiError(status.BAD_REQUEST, "Please provide a valid email address")

    _, domain = cleaned.rsplit("@", 1)
    admin_blocked = await get_admin_blocked_domains()

    if _matches_domain_or_subdomain(domain, BUILTIN_DISPOSABLE_DOMAINS) or _matches_domain_or_subdomain(
        domain, admin_blocked
    ):
        raise ApiError(
            status.BAD_REQUEST,
            "Disposable or temporary email addresses are not allowed.",
        )

    has_mx = await verify_domain_has_mx(domain)
    if not has_mx:
        raise ApiError(
            status.BAD_REQUEST,
            "Email domain cannot receive emails. Please use a valid email address.",
        )

    return canonicalize_email(cleaned)


async def list_blocked_domains_summary() -> dict[str, Any]:
    admin_rows = (
        await DisposableEmailDomain.get_pymongo_collection()
        .find({"isBlocked": True})
        .sort([("createdAt", -1)])
        .to_list(length=1000)
    )
    return {
        "builtinCount": len(BUILTIN_DISPOSABLE_DOMAINS),
        "builtinSample": sorted(BUILTIN_DISPOSABLE_DOMAINS)[:20],
        "customDomains": [
            {
                "_id": str(r["_id"]),
                "domain": r["domain"],
                "source": r.get("source", "admin"),
                "createdAt": r.get("createdAt"),
            }
            for r in admin_rows
        ],
    }
