from src.mail.base_email_temp import esc, render_email_layout


def bkash_config_alert_email_temp(data: dict) -> str:
    event = str(data.get("event", "UPDATED")).upper()
    actor_email = esc(data.get("actorEmail", "Unknown"))
    actor_role = esc(data.get("actorRole", "SUPER_ADMIN"))
    prev_number = esc(data.get("previousNumber", "—"))
    new_number = esc(data.get("newNumber", "—"))
    ip = esc(data.get("ip", "unknown"))
    user_agent = esc(data.get("userAgent", "Unknown"))
    timestamp = esc(data.get("timestamp", "Just now"))

    is_failed = event == "FAILED"
    badge = "Security Warning" if is_failed else "Security Alert"
    title = (
        "Blocked bKash Number Change Attempt"
        if is_failed
        else "Receiving bKash Number Updated"
    )
    summary = (
        "Someone attempted to change the receiving bKash top-up number but failed Super Admin password verification."
        if is_failed
        else "The receiving bKash top-up number on your platform was updated by a Super Admin."
    )

    body = f"""
      <p style="margin:0 0 16px 0;font-size:15px;line-height:1.65;color:#111111;">
        {summary}
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F4F5F7;border-radius:14px;padding:16px 20px;margin-bottom:18px;">
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">Actor</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{actor_email} ({actor_role})</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">Previous Number</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{prev_number}</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">{"Attempted Number" if is_failed else "New Number"}</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:700;color:#D32F3F;">{new_number}</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">IP Address</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{ip}</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">Device / User-Agent</td>
          <td align="right" style="padding:7px 0;font-size:12px;font-weight:500;color:#111111;">{user_agent[:120]}</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">Timestamp (UTC)</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{timestamp}</td>
        </tr>
      </table>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#FCECEF;border-radius:12px;padding:14px 16px;">
        <tr>
          <td style="font-size:13px;line-height:1.55;color:#111111;">
            <strong style="color:#D32F3F;">Wasn&rsquo;t you?</strong> Immediately change the Super Admin password, revoke all active sessions, and verify the receiving bKash number in the Admin Dashboard.
          </td>
        </tr>
      </table>
    """
    return render_email_layout(
        badge_text=badge,
        title=title,
        body_html=body,
    )
