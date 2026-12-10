from src.mail.base_email_temp import esc, render_email_layout


def new_device_login_email_temp(data: dict) -> str:
    name = esc(data.get("name", "Player"))
    device = esc(data.get("device", "Unknown Device"))
    ip = esc(data.get("ip", "Unknown IP"))
    login_time = esc(data.get("time", "Just now"))

    body = f"""
      <p style="margin:0 0 14px 0;font-size:15px;line-height:1.65;color:#111111;">
        Hello <strong>{name}</strong>,
      </p>
      <p style="margin:0 0 18px 0;font-size:15px;line-height:1.65;color:#63666B;">
        Your account was signed into from a new device or browser. Here are the session details:
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F4F5F7;border-radius:14px;padding:16px 20px;margin-bottom:18px;">
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">Device &amp; Browser</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{device}</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">IP Address</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{ip}</td>
        </tr>
        <tr>
          <td style="padding:7px 0;font-size:13px;color:#63666B;">Timestamp</td>
          <td align="right" style="padding:7px 0;font-size:13px;font-weight:600;color:#111111;">{login_time}</td>
        </tr>
      </table>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#FCECEF;border-radius:12px;padding:14px 16px;">
        <tr>
          <td style="font-size:13px;line-height:1.55;color:#111111;">
            <strong style="color:#D32F3F;">Wasn&rsquo;t you?</strong> Reset your password immediately and revoke all active sessions.
          </td>
        </tr>
      </table>
    """
    return render_email_layout(
        badge_text="Security Alert",
        title="New Device Sign-in Detected",
        body_html=body,
    )
