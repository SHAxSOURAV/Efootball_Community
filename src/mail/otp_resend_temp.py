from src.mail.base_email_temp import esc, render_email_layout, render_otp_block


def otp_resend_temp(data: dict) -> str:
    name = esc(data.get("user", "Player"))
    code = data.get("code") or data.get("activationCode") or ""
    expires = data.get("expiresIn") or data.get("activationCodeExpire") or 5

    body = f"""
      <p style="margin:0 0 14px 0;font-size:15px;line-height:1.65;color:#111111;">
        Hello <strong>{name}</strong>,
      </p>
      <p style="margin:0 0 6px 0;font-size:15px;line-height:1.65;color:#63666B;">
        You requested a new verification code. Your previous activation code has been replaced with the code below:
      </p>
      {render_otp_block(code, expires)}
      <p style="margin:0;font-size:13px;line-height:1.6;color:#63666B;">
        If you did not request a new code, please secure your account or reach out to our support team.
      </p>
    """
    return render_email_layout(
        badge_text="New Activation Code",
        title="Here Is Your Fresh OTP",
        body_html=body,
    )
