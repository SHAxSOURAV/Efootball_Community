from src.error.api_error import ApiError
from src.mail.account_status_email_temp import account_status_email_temp
from src.mail.bkash_config_alert_email_temp import bkash_config_alert_email_temp
from src.mail.giveaway_winner_email_temp import giveaway_winner_email_temp
from src.mail.new_device_login_email_temp import new_device_login_email_temp
from src.mail.otp_resend_temp import otp_resend_temp
from src.mail.reset_pass_email_temp import reset_pass_email_temp
from src.mail.sign_up_email_temp import sign_up_email_temp
from src.util.http_status import status
from src.util.logger import error_logger
from src.util.send_email import send_email


async def send_activation_email(email: str, data: dict) -> None:
    try:
        await send_email(
            {
                "email": email,
                "subject": "Activate Your Account",
                "html": sign_up_email_temp(
                    {
                        "user": data["user"],
                        "activationCode": data["activationCode"],
                        "activationCodeExpire": str(data["activationCodeExpire"]),
                    }
                ),
            }
        )
    except Exception as error:
        error_logger.error(f"Activation email failed ({email}): {error}")
        raise ApiError(status.INTERNAL_SERVER_ERROR, "Email was not sent") from error


async def send_otp_resend_email(email: str, data: dict) -> None:
    try:
        await send_email(
            {
                "email": email,
                "subject": "New Activation Code",
                "html": otp_resend_temp(
                    {
                        "user": data["user"],
                        "code": str(data["activationCode"]),
                        "expiresIn": data["activationCodeExpire"],
                        "activationCode": str(data["activationCode"]),
                        "activationCodeExpire": data["activationCodeExpire"],
                    }
                ),
            }
        )
    except Exception as error:
        error_logger.error(f"Activation email failed ({email}): {error}")
        raise ApiError(status.INTERNAL_SERVER_ERROR, "Email was not sent") from error


async def send_reset_password_email(email: str, data: dict) -> None:
    try:
        await send_email(
            {
                "email": email,
                "subject": "Password Reset Code",
                "html": reset_pass_email_temp(
                    {
                        "name": data["user"],
                        "verificationCode": str(data["verificationCode"]),
                        "verificationCodeExpire": data["verificationCodeExpire"],
                    }
                ),
            }
        )
    except Exception as error:
        error_logger.error(f"Activation email failed ({email}): {error}")
        raise ApiError(status.INTERNAL_SERVER_ERROR, "Email was not sent") from error


async def send_new_device_login_email(email: str, data: dict) -> None:
    try:
        await send_email(
            {
                "email": email,
                "subject": "Security Alert: New Sign-in to Your Account",
                "html": new_device_login_email_temp(data),
            }
        )
    except Exception as error:
        print(f"Failed to send new device login email: {error}")


async def send_account_status_email(email: str, data: dict) -> None:
    action = data.get("action", "STATUS_CHANGE").upper()
    subjects = {
        "BAN": "Important Notice: Your Account Has Been Banned",
        "SUSPEND": "Important Notice: Your Account Has Been Temporarily Suspended",
        "UNAPPROVE": "Important Notice: Your Account Access Has Been Revoked",
        "UNBAN": "Good News: Your Account Has Been Restored",
        "ACTIVE": "Good News: Your Account Has Been Activated",
    }
    subject = subjects.get(action, f"Notice: Account Status Updated to {action}")
    try:
        await send_email(
            {
                "email": email,
                "subject": subject,
                "html": account_status_email_temp(data),
            }
        )
    except Exception as error:
        print(f"Failed to send account status email: {error}")


async def send_giveaway_winner_email(email: str, data: dict) -> None:
    await send_email(
        {
            "email": email,
            "subject": f"You Won: {data.get('giveawayTitle', 'Efootball Giveaway')}",
            "html": giveaway_winner_email_temp(data),
        }
    )


async def send_bkash_config_alert_email(email: str, data: dict) -> None:
    is_failed = str(data.get("event", "")).upper() == "FAILED"
    subject = (
        "Security Warning: Blocked bKash Number Change Attempt"
        if is_failed
        else "Security Alert: Receiving bKash Number Changed"
    )
    try:
        await send_email(
            {
                "email": email,
                "subject": subject,
                "html": bkash_config_alert_email_temp(data),
            }
        )
    except Exception as error:
        error_logger.error(f"Failed to send bKash config alert email ({email}): {error}")


class EmailHelpers:
    send_activation_email = staticmethod(send_activation_email)
    send_otp_resend_email = staticmethod(send_otp_resend_email)
    send_reset_password_email = staticmethod(send_reset_password_email)
    send_new_device_login_email = staticmethod(send_new_device_login_email)
    send_account_status_email = staticmethod(send_account_status_email)
    send_giveaway_winner_email = staticmethod(send_giveaway_winner_email)
    send_bkash_config_alert_email = staticmethod(send_bkash_config_alert_email)
