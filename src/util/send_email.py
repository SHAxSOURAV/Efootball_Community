from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from functools import lru_cache

import aiosmtplib

from src.config import config
from src.connection.connect_redis import get_redis_client
from src.mail.base_email_temp import BRAND_LOGO_CID, BRAND_LOGO_PATH, html_to_plain_text


@lru_cache(maxsize=1)
def _load_brand_logo() -> bytes | None:
    """Read the bundled brand logo once for inline CID embedding in SMTP emails."""
    if not BRAND_LOGO_PATH.is_file():
        return None
    return BRAND_LOGO_PATH.read_bytes()


def build_email_message(options: dict) -> EmailMessage:
    """Construct a spam-safe multipart/alternative email with an inline CID brand logo."""
    sender_email = (config.smtp.smtp_mail or "").strip()
    sender_domain = sender_email.rsplit("@", 1)[-1] if "@" in sender_email else "localhost"
    html_body = options["html"]
    plain_text = options.get("text") or html_to_plain_text(html_body)

    message = EmailMessage()
    message["From"] = f"{config.smtp.NAME} <{sender_email}>"
    message["Reply-To"] = sender_email
    message["To"] = options["email"]
    message["Subject"] = options["subject"]
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(domain=sender_domain)
    message["X-Auto-Response-Suppress"] = "All"

    message.set_content(plain_text, subtype="plain", charset="utf-8")
    message.add_alternative(html_body, subtype="html", charset="utf-8")

    if f"cid:{BRAND_LOGO_CID}" in html_body:
        logo_bytes = _load_brand_logo()
        payload = message.get_payload()
        if (
            logo_bytes
            and isinstance(payload, list)
            and len(payload) > 1
            and isinstance(payload[1], EmailMessage)
        ):
            payload[1].add_related(
                logo_bytes,
                maintype="image",
                subtype="jpeg",
                cid=f"<{BRAND_LOGO_CID}>",
                filename="efootball-logo.jpg",
                disposition="inline",
            )

    return message


def smtp_daily_counter_key(day_str: str | None = None) -> str:
    day = day_str or datetime.now(UTC).strftime("%Y-%m-%d")
    return f"smtp:daily_sent:{day}"


async def _record_daily_smtp_sent() -> None:
    """Best-effort atomic counter for daily SMTP emails (fail-open if Redis is offline)."""
    client = get_redis_client()
    if client is None:
        return
    try:
        key = smtp_daily_counter_key()
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, 26 * 3600)
    except Exception:
        pass


async def send_email(options: dict) -> None:
    message = build_email_message(options)
    port = config.smtp.smtp_port or 587

    await aiosmtplib.send(
        message,
        hostname=config.smtp.smtp_host,
        port=port,
        username=config.smtp.smtp_mail,
        password=config.smtp.smtp_password,
        use_tls=port == 465,
        start_tls=port != 465,
        timeout=15.0,
    )
    await _record_daily_smtp_sent()
