from src.mail.base_email_temp import esc, render_email_layout, render_otp_block


def reset_pass_email_temp(data: dict) -> str:
    name = esc(data.get("name", "Player"))
    code = data.get("verificationCode", "")
    expires = data.get("verificationCodeExpire", 5)

    body = f"""
      <p style="margin:0 0 14px 0;font-size:15px;line-height:1.65;color:#111111;">
        Hello <strong>{name}</strong>,
      </p>
      <p style="margin:0 0 6px 0;font-size:15px;line-height:1.65;color:#63666B;">
        We received a request to reset your password. Use the one-time code below to continue:
      </p>
      {render_otp_block(code, expires)}
      <p style="margin:0;font-size:13px;line-height:1.6;color:#63666B;">
        This code works only once. If you did not request a password reset, you can safely ignore this email.
      </p>
    """
    return render_email_layout(
        badge_text="Password Reset",
        title="Reset Your Password",
        body_html=body,
    )
