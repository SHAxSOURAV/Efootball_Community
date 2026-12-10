from src.mail.base_email_temp import esc, render_email_layout, render_otp_block


def sign_up_email_temp(data: dict) -> str:
    name = esc(data.get("user", "Player"))
    code = data.get("activationCode", "")
    expires = data.get("activationCodeExpire", 5)

    body = f"""
      <p style="margin:0 0 14px 0;font-size:15px;line-height:1.65;color:#111111;">
        Hello <strong>{name}</strong>,
      </p>
      <p style="margin:0 0 6px 0;font-size:15px;line-height:1.65;color:#63666B;">
        Welcome to Efootball Community. Enter the verification code below to activate your account:
      </p>
      {render_otp_block(code, expires)}
      <p style="margin:0;font-size:13px;line-height:1.6;color:#63666B;">
        Never share this code with anyone. If you did not create an account, you can safely ignore this email.
      </p>
    """
    return render_email_layout(
        badge_text="Account Activation",
        title="Verify Your Email",
        body_html=body,
    )
