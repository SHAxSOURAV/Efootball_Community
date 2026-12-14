from src.mail.base_email_temp import BRAND_LOGO_CID, BRAND_LOGO_PATH
from src.mail.sign_up_email_temp import sign_up_email_temp
from src.util.send_email import build_email_message


def test_signup_email_uses_inline_cid_logo_and_avoids_spam_keywords() -> None:
    """Verification emails embed the bundled logo via CID and avoid promotional triggers."""
    assert BRAND_LOGO_PATH.is_file()

    html_body = sign_up_email_temp(
        {"user": "Sourav", "activationCode": "123456", "activationCodeExpire": "5"}
    )

    assert f"cid:{BRAND_LOGO_CID}" in html_body
    assert "123456" in html_body
    assert "Lottery" not in html_body
    assert "Giveaway" not in html_body


def test_build_email_message_includes_plaintext_and_inline_image() -> None:
    """SMTP message is multipart/alternative with text/plain and inline CID JPEG."""
    html_body = sign_up_email_temp(
        {"user": "Sourav", "activationCode": "654321", "activationCodeExpire": "5"}
    )
    msg = build_email_message(
        {
            "email": "player@example.com",
            "subject": "Activate Your Account",
            "html": html_body,
        }
    )

    assert msg["To"] == "player@example.com"
    assert msg["Subject"] == "Activate Your Account"
    assert msg["Message-ID"] is not None
    assert msg["Reply-To"] is not None
    assert msg.get_content_type() == "multipart/alternative"

    parts = msg.get_payload()
    assert len(parts) == 2
    assert parts[0].get_content_type() == "text/plain"
    assert "654321" in parts[0].get_content()

    related_part = parts[1]
    assert related_part.get_content_type() == "multipart/related"
    related_items = related_part.get_payload()
    assert related_items[0].get_content_type() == "text/html"
    assert related_items[1].get_content_type() == "image/jpeg"
    assert related_items[1]["Content-ID"] == f"<{BRAND_LOGO_CID}>"
