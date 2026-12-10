from src.mail.base_email_temp import esc, render_email_layout


def account_status_email_temp(data: dict) -> str:
    name = esc(data.get("name", "Player"))
    action = str(data.get("action", "STATUS_CHANGE")).upper()
    reason = esc(data.get("reason", "No specific reason provided."))
    expires_at = data.get("expiresAt")

    status_titles = {
        "BAN": "Account Banned",
        "SUSPEND": "Account Suspended",
        "UNAPPROVE": "Account Access Revoked",
        "UNBAN": "Account Re-activated",
        "ACTIVE": "Account Restored",
    }
    badge_styles = {
        "BAN": ("#FCECEF", "#D32F3F"),
        "SUSPEND": ("#FEF3C7", "#B45309"),
        "UNAPPROVE": ("#FCECEF", "#D32F3F"),
        "UNBAN": ("#E6F4F1", "#0F766E"),
        "ACTIVE": ("#E6F4F1", "#0F766E"),
    }

    title = status_titles.get(action, f"Account Status: {action}")
    badge_bg, badge_color = badge_styles.get(action, ("#F4F5F7", "#111111"))

    expiry_block = ""
    if expires_at:
        expiry_block = f"""
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F4F5F7;border-radius:12px;padding:12px 16px;margin-bottom:16px;">
            <tr>
              <td style="font-size:13px;color:#111111;">
                <strong>Suspension Expiry:</strong> {esc(expires_at)}
              </td>
            </tr>
          </table>
        """

    is_restriction = action in ("BAN", "SUSPEND", "UNAPPROVE")
    follow_up = (
        "If you believe this was taken in error or wish to appeal, reply to this email or contact our support team."
        if is_restriction
        else "You can now sign back into your account and resume using all platform features."
    )

    body = f"""
      <p style="margin:0 0 14px 0;font-size:15px;line-height:1.65;color:#111111;">
        Hello <strong>{name}</strong>,
      </p>
      <p style="margin:0 0 18px 0;font-size:15px;line-height:1.65;color:#63666B;">
        This is an official administrative notice regarding your account status on Efootball Community.
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F4F5F7;border-radius:14px;padding:16px 20px;margin-bottom:16px;">
        <tr>
          <td>
            <div style="font-size:11px;font-weight:700;letter-spacing:0.8px;text-transform:uppercase;color:#63666B;margin-bottom:6px;">
              Administrative Note / Reason
            </div>
            <div style="font-size:14px;line-height:1.55;color:#111111;">
              {reason}
            </div>
          </td>
        </tr>
      </table>
      {expiry_block}
      <p style="margin:0;font-size:13px;line-height:1.6;color:#63666B;">
        {follow_up}
      </p>
    """
    return render_email_layout(
        badge_text=title,
        title=title,
        body_html=body,
        badge_bg=badge_bg,
        badge_color=badge_color,
    )
