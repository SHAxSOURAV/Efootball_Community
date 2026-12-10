import html
import os
import re
from datetime import UTC, datetime
from pathlib import Path

BRAND_LOGO_CID = "efootball_logo"
BRAND_LOGO_PATH = Path(__file__).resolve().parent / "assets" / "efootball-logo.jpg"

DEFAULT_ICON_URL = (
    "https://res.cloudinary.com/qvrz4xp8/image/upload/"
    "w_128,h_128,c_fit,f_auto,q_auto/v1796642662/efootball/branding/efootball-icon.png"
)
DEFAULT_LANDSCAPE_URL = (
    "https://res.cloudinary.com/qvrz4xp8/image/upload/"
    "w_320,c_fit,f_auto,q_auto/v1796642679/efootball/branding/efootball-landscape.png"
)


def esc(value: object) -> str:
    """Escape dynamic values before interpolating into HTML email templates."""
    return html.escape(str(value or ""), quote=True)


def html_to_plain_text(html_content: str) -> str:
    """Convert HTML email content into a readable plain-text fallback for multipart/alternative."""
    without_style = re.sub(
        r"<(style|script)\b[^>]*>.*?</\1>", "", html_content, flags=re.IGNORECASE | re.DOTALL
    )
    with_breaks = re.sub(
        r"<(?:/p|/div|/h[1-6]|/tr|br\s*/?)>", "\n", without_style, flags=re.IGNORECASE
    )
    stripped = re.sub(r"<[^>]+>", " ", with_breaks)
    unescaped = html.unescape(stripped)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in unescaped.splitlines()]
    return "\n".join(line for line in lines if line)


def render_otp_block(code: object, expires_minutes: object) -> str:
    """Render a high-contrast, email-client-safe OTP verification code card."""
    safe_code = esc(code)
    safe_exp = esc(expires_minutes)
    return f"""
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:24px 0;">
        <tr>
          <td align="center" style="background-color:#F4F5F7;border-radius:14px;padding:22px 16px;">
            <div style="font-size:11px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#63666B;margin-bottom:8px;">
              Verification Code
            </div>
            <div style="font-family:'SFMono-Regular',Consolas,'Liberation Mono',Menlo,monospace;font-size:32px;font-weight:800;letter-spacing:8px;color:#D32F3F;line-height:1.2;">
              {safe_code}
            </div>
            <div style="font-size:13px;color:#63666B;margin-top:10px;">
              Expires in <strong style="color:#111111;">{safe_exp} minutes</strong>
            </div>
          </td>
        </tr>
      </table>
    """


def render_email_layout(
    *,
    badge_text: str,
    title: str,
    body_html: str,
    badge_bg: str = "#FCECEF",
    badge_color: str = "#D32F3F",
) -> str:
    """Shared minimalist fintech email layout using Efootball Community branding."""
    if BRAND_LOGO_PATH.is_file():
        cid_src = f"cid:{BRAND_LOGO_CID}"
        icon_url = cid_src
        landscape_url = cid_src
    else:
        icon_url = esc(os.environ.get("EMAIL_TEMP_IMAGE") or DEFAULT_ICON_URL)
        landscape_url = esc(
            os.environ.get("EMAIL_TEMP_LANDSCAPE_IMAGE") or DEFAULT_LANDSCAPE_URL
        )
    brand_name = esc(os.environ.get("SERVICE_NAME") or "Efootball Community")
    support_email = esc(
        os.environ.get("FROM_EMAIL")
        or os.environ.get("SMTP_MAIL")
        or "support@example.com"
    )
    year = datetime.now(UTC).year

    return f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{esc(title)}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#F4F5F7;font-family:-apple-system,BlinkMacSystemFont,'Inter','Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111111;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F4F5F7;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#FFFFFF;border-radius:18px;overflow:hidden;">
            <tr>
              <td style="height:4px;background-color:#D32F3F;font-size:0;line-height:0;">&nbsp;</td>
            </tr>
            <tr>
              <td align="center" style="padding:28px 32px 12px 32px;">
                <img src="{landscape_url}" alt="{brand_name}" width="132" style="display:block;width:132px;max-width:100%;height:auto;border-radius:16px;border:0;" />
              </td>
            </tr>
            <tr>
              <td style="padding:8px 32px 32px 32px;">
                <div style="text-align:center;margin-bottom:14px;">
                  <span style="display:inline-block;background-color:{esc(badge_bg)};color:{esc(badge_color)};font-size:12px;font-weight:700;letter-spacing:0.4px;padding:6px 14px;border-radius:9999px;">
                    {esc(badge_text)}
                  </span>
                </div>
                <h1 style="margin:0 0 18px 0;font-size:22px;font-weight:700;line-height:1.3;text-align:center;color:#111111;">
                  {esc(title)}
                </h1>
                {body_html}
              </td>
            </tr>
            <tr>
              <td style="background-color:#F4F5F7;padding:20px 32px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td width="44" valign="middle">
                      <img src="{icon_url}" alt="{brand_name} Icon" width="40" height="40" style="display:block;width:40px;height:40px;border-radius:10px;border:0;" />
                    </td>
                    <td valign="middle" style="padding-left:12px;">
                      <div style="font-size:13px;font-weight:700;color:#111111;">{brand_name}</div>
                      <div style="font-size:12px;color:#63666B;margin-top:2px;">
                        Need help? <a href="mailto:{support_email}" style="color:#D32F3F;text-decoration:none;font-weight:600;">{support_email}</a>
                      </div>
                    </td>
                  </tr>
                </table>
                <div style="margin-top:14px;font-size:11px;color:#63666B;">
                  &copy; {year} {brand_name}. Account &amp; Security Notifications. All rights reserved.
                </div>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
