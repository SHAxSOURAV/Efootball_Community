import html
import os
import re
from datetime import UTC, datetime

from src.app.module.legal.legal_constants import (
    LEGAL_DEFAULT_EFFECTIVE_DATE,
    LEGAL_DEFAULT_VERSION,
    build_default_privacy_policy,
    build_default_terms_and_conditions,
    get_legal_contact_email,
)
from src.app.module.legal.legal_model import LegalDocType

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")

_URL_ALIASES: dict[str, str] = {
    "privacy_policy": LegalDocType.PRIVACY_POLICY.value,
    "privacy-policy": LegalDocType.PRIVACY_POLICY.value,
    "terms_and_conditions": LegalDocType.TERMS_AND_CONDITIONS.value,
    "terms-and-conditions": LegalDocType.TERMS_AND_CONDITIONS.value,
    "terms": LegalDocType.TERMS_AND_CONDITIONS.value,
}


def resolve_doc_type(raw_type: str) -> LegalDocType | None:
    """Resolve canonical or URL-friendly legal doc_type slug."""
    mapped = _URL_ALIASES.get(raw_type.strip().lower())
    if not mapped:
        return None
    return LegalDocType(mapped)


def _format_inline(escaped_text: str) -> str:
    def _replace_link(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        if url.startswith(("https://", "http://", "mailto:", "/")):
            return (
                f'<a href="{url}" style="color:#D32F3F;text-decoration:none;'
                f'font-weight:600;">{label}</a>'
            )
        return label

    out = _LINK_RE.sub(_replace_link, escaped_text)
    out = _BOLD_RE.sub(r"<strong>\1</strong>", out)
    out = _CODE_RE.sub(
        r'<code style="background:#F4F5F7;padding:2px 6px;border-radius:4px;">\1</code>',
        out,
    )
    return out


def markdown_to_safe_html(markdown_text: str) -> str:
    """Escape raw HTML and render clean Markdown blocks safely without XSS risk."""
    blocks: list[str] = []
    in_list = False

    def _close_list() -> None:
        nonlocal in_list
        if in_list:
            blocks.append("</ul>")
            in_list = False

    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            _close_list()
            continue

        escaped = html.escape(line, quote=True)
        if escaped.startswith("### "):
            _close_list()
            blocks.append(
                f'<h3 style="margin:20px 0 8px 0;font-size:16px;font-weight:700;color:#111111;">'
                f"{_format_inline(escaped[4:])}</h3>"
            )
        elif escaped.startswith("## "):
            _close_list()
            blocks.append(
                f'<h2 style="margin:24px 0 10px 0;font-size:18px;font-weight:700;color:#111111;">'
                f"{_format_inline(escaped[3:])}</h2>"
            )
        elif escaped.startswith("# "):
            _close_list()
            blocks.append(
                f'<h2 style="margin:24px 0 10px 0;font-size:20px;font-weight:700;color:#111111;">'
                f"{_format_inline(escaped[2:])}</h2>"
            )
        elif escaped.startswith(("- ", "* ")):
            if not in_list:
                blocks.append(
                    '<ul style="margin:8px 0 16px 20px;padding:0;color:#374151;line-height:1.7;">'
                )
                in_list = True
            blocks.append(
                f'<li style="margin-bottom:6px;">{_format_inline(escaped[2:])}</li>'
            )
        else:
            _close_list()
            blocks.append(
                f'<p style="margin:0 0 14px 0;font-size:15px;line-height:1.7;color:#374151;">'
                f"{_format_inline(escaped)}</p>"
            )

    _close_list()
    return "\n".join(blocks)


def default_legal_document(doc_type: LegalDocType) -> dict[str, str]:
    """Fallback feature-complete Efootball Community legal document until published in DB."""
    contact = get_legal_contact_email()
    if doc_type == LegalDocType.PRIVACY_POLICY:
        return {
            "doc_type": doc_type.value,
            "title": "Privacy Policy",
            "version": LEGAL_DEFAULT_VERSION,
            "effective_date": LEGAL_DEFAULT_EFFECTIVE_DATE,
            "content": build_default_privacy_policy(contact),
        }

    return {
        "doc_type": doc_type.value,
        "title": "Terms & Conditions",
        "version": LEGAL_DEFAULT_VERSION,
        "effective_date": LEGAL_DEFAULT_EFFECTIVE_DATE,
        "content": build_default_terms_and_conditions(contact),
    }


def render_legal_page_html(
    *,
    title: str,
    markdown_content: str,
    version: str,
    effective_date: str,
) -> str:
    """Render a public, no-login-wall, CSP-compliant HTML page for App Store & Play Store."""
    contact = html.escape(
        os.environ.get("FROM_EMAIL")
        or os.environ.get("SMTP_MAIL")
        or "support@example.com",
        quote=True,
    )
    app_name = html.escape(
        os.environ.get("SERVICE_NAME") or "ECommunity", quote=True
    )
    developer_name = html.escape(
        os.environ.get("DEVELOPER_NAME") or "Sadim Hasan", quote=True
    )
    safe_title = html.escape(title, quote=True)
    safe_version = html.escape(version, quote=True)
    safe_date = html.escape(effective_date[:10], quote=True)
    body_html = markdown_to_safe_html(markdown_content)
    year = datetime.now(UTC).year

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_title} — {app_name}</title>
</head>
<body style="margin:0;padding:0;background:#F4F5F7;font-family:-apple-system,BlinkMacSystemFont,'Inter','Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111111;">
  <main style="max-width:760px;margin:32px auto;padding:0 16px;">
    <article style="background:#FFFFFF;border-radius:18px;padding:36px 32px;">
      <div style="margin-bottom:14px;">
        <span style="display:inline-block;background:#FCECEF;color:#D32F3F;font-size:12px;font-weight:700;padding:5px 12px;border-radius:9999px;">
          {app_name} &bull; Version {safe_version}
        </span>
      </div>
      <h1 style="margin:0 0 8px 0;font-size:28px;font-weight:800;color:#111111;">{safe_title}</h1>
      <p style="margin:0 0 24px 0;font-size:13px;color:#63666B;">
        Effective Date: {safe_date} &bull; Developer: {developer_name} &bull; Package: <code>com.efootball.community</code> &bull; Contact: <a href="mailto:{contact}" style="color:#D32F3F;text-decoration:none;">{contact}</a>
      </p>
      {body_html}
      <hr style="border:none;border-top:1px solid #F4F5F7;margin:28px 0 18px 0;">
      <footer style="font-size:12px;color:#63666B;display:flex;flex-wrap:wrap;gap:14px;justify-content:space-between;">
        <span>&copy; {year} {app_name} &bull; Developed by {developer_name} (com.efootball.community). All rights reserved.</span>
        <span>
          <a href="/privacy-policy" style="color:#111111;text-decoration:none;margin-right:12px;">Privacy Policy</a>
          <a href="/terms" style="color:#111111;text-decoration:none;margin-right:12px;">Terms &amp; Conditions</a>
          <a href="/account-deletion" style="color:#D32F3F;text-decoration:none;">Account Deletion</a>
        </span>
      </footer>
    </article>
  </main>
</body>
</html>"""


def render_account_deletion_html() -> str:
    """Public Google Play 2026 compliant Account & Data Deletion instructions page."""
    contact = get_legal_contact_email()
    markdown = (
        "## How to Delete Your Account & Data\n"
        "You can request permanent deletion of your **Efootball Community** account and associated personal data at any time:\n\n"
        "- **In-App Deletion (Instant)**: Open the app, go to **Profile -> Account -> Delete Account**, and complete security confirmation (`DELETE /api/v1/auth/me`).\n"
        f"- **Web / Support Request**: If you cannot access the app, email [{contact}](mailto:{contact}) from your registered email address with the subject `Account Deletion Request`.\n\n"
        "## What Happens When You Delete\n"
        "- Your account is deactivated immediately and all active device sessions are revoked.\n"
        "- Your account enters a **30-day soft-delete retention window** (you can cancel deletion by signing back in within 30 days).\n"
        "- After **30 days**, automated cleanup permanently purges your auth credentials, user profile, and profile media. Temporary media expires in **2 days**, exports in **7 days**, chat attachments in **180 days**, and compliance documents in **365 days**. Immutable ledger, escrow dispute, and consent logs may be retained as required for fraud defense and accounting."
    )
    return render_legal_page_html(
        title="Account & Data Deletion",
        markdown_content=markdown,
        version=LEGAL_DEFAULT_VERSION,
        effective_date=LEGAL_DEFAULT_EFFECTIVE_DATE,
    )
