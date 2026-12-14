import re

from pydantic import AliasChoices, BaseModel, Field, field_validator

from src.util.text_validators import reject_emojis

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
SEMVER_REGEX = re.compile(r"^\d+\.\d+\.\d+$")


def check_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not EMAIL_REGEX.match(cleaned):
        raise ValueError("Please provide a valid email address")
    return cleaned


def check_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters")
    return value


def check_non_empty(value: str, message: str) -> str:
    if not value:
        raise ValueError(message)
    return value


class RegisterBody(BaseModel):
    name: str | None = Field(default=None, max_length=24)
    email: str
    password: str
    confirmPassword: str
    referralCode: str | None = Field(default=None, max_length=24)
    deviceId: str | None = Field(default=None, max_length=128)
    acceptedTerms: bool = Field(
        validation_alias=AliasChoices("acceptedTerms", "accepted_terms")
    )
    acceptedPrivacy: bool = Field(
        validation_alias=AliasChoices("acceptedPrivacy", "accepted_privacy")
    )
    termsVersion: str = Field(
        validation_alias=AliasChoices("termsVersion", "terms_version")
    )
    privacyVersion: str = Field(
        validation_alias=AliasChoices("privacyVersion", "privacy_version")
    )

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return check_email(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return check_password(v)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if len(cleaned) > 24:
            raise ValueError("Full name must be at most 24 characters")
        return reject_emojis(cleaned, "Name")

    @field_validator("referralCode")
    @classmethod
    def validate_referral_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().upper()
        return cleaned or None

    @field_validator("deviceId")
    @classmethod
    def validate_device_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("confirmPassword")
    @classmethod
    def validate_confirm(cls, v: str) -> str:
        return check_non_empty(v, "Confirm password is required")

    @field_validator("acceptedTerms", "acceptedPrivacy")
    @classmethod
    def validate_consent(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError(
                "You must accept both Terms & Conditions and Privacy Policy"
            )
        return v

    @field_validator("termsVersion", "privacyVersion")
    @classmethod
    def validate_legal_version(cls, v: str) -> str:
        cleaned = v.strip()
        if not SEMVER_REGEX.match(cleaned):
            raise ValueError("Legal document version must follow semver e.g. '1.0.0'")
        return cleaned


class Register(BaseModel):
    body: RegisterBody


class LoginBody(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return check_email(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return check_non_empty(v, "Password is required")


class Login(BaseModel):
    body: LoginBody


class ActivateAccountBody(BaseModel):
    email: str
    activationCode: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return check_email(v)

    @field_validator("activationCode")
    @classmethod
    def validate_code(cls, v: str) -> str:
        return check_non_empty(v, "Code is required")


class ActivateAccount(BaseModel):
    body: ActivateAccountBody


class EmailOnlyBody(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return check_email(v)


class EmailOnly(BaseModel):
    body: EmailOnlyBody


class ForgetPassOtpVerifyBody(BaseModel):
    email: str
    code: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return check_email(v)

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        return check_non_empty(v, "Code is required")


class ForgetPassOtpVerify(BaseModel):
    body: ForgetPassOtpVerifyBody


class ResetPasswordBody(BaseModel):
    email: str
    newPassword: str | None = None
    confirmPassword: str | None = None
    skip: bool = False

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return check_email(v)

    @field_validator("newPassword")
    @classmethod
    def validate_new_password(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        return check_password(v)

    @field_validator("confirmPassword")
    @classmethod
    def validate_confirm(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        return v


class ResetPassword(BaseModel):
    body: ResetPasswordBody


class ChangePasswordBody(BaseModel):
    oldPassword: str
    newPassword: str
    confirmPassword: str

    @field_validator("newPassword")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return check_password(v)

    @field_validator("oldPassword")
    @classmethod
    def validate_old(cls, v: str) -> str:
        return check_non_empty(v, "Old password is required")

    @field_validator("confirmPassword")
    @classmethod
    def validate_confirm(cls, v: str) -> str:
        return check_non_empty(v, "Confirm password is required")


class ChangePassword(BaseModel):
    body: ChangePasswordBody


class RefreshTokenBody(BaseModel):
    refreshToken: str | None = None  # may come from the cookie instead


class RefreshToken(BaseModel):
    body: RefreshTokenBody


class DeleteMeBody(BaseModel):
    password: str | None = None


class DeleteMe(BaseModel):
    body: DeleteMeBody


class GoogleSignInBody(BaseModel):
    idToken: str
    referralCode: str | None = Field(default=None, max_length=24)
    deviceId: str | None = Field(default=None, max_length=128)

    @field_validator("idToken")
    @classmethod
    def validate_id_token(cls, v: str) -> str:
        return check_non_empty(v, "idToken is required")

    @field_validator("referralCode")
    @classmethod
    def validate_referral_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().upper()
        return cleaned or None

    @field_validator("deviceId")
    @classmethod
    def validate_device_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class GoogleSignIn(BaseModel):
    body: GoogleSignInBody


class AppleSignInBody(BaseModel):
    identityToken: str
    name: str | None = None
    referralCode: str | None = Field(default=None, max_length=24)
    deviceId: str | None = Field(default=None, max_length=128)

    @field_validator("identityToken")
    @classmethod
    def validate_identity_token(cls, v: str) -> str:
        return check_non_empty(v, "identityToken is required")

    @field_validator("referralCode")
    @classmethod
    def validate_referral_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().upper()
        return cleaned or None

    @field_validator("deviceId")
    @classmethod
    def validate_device_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AppleSignIn(BaseModel):
    body: AppleSignInBody


class AuthValidation:
    sign_in = Login
    sign_up = Register
    google_sign_in = GoogleSignIn
    apple_sign_in = AppleSignIn
    resend_otp = EmailOnly
    verify_otp = ForgetPassOtpVerify
    forgot_password = EmailOnly
    delete_me = DeleteMe

    register = Register
    login = Login
    activate_account = ActivateAccount
    email_only = EmailOnly
    forget_pass_otp_verify = ForgetPassOtpVerify
    reset_password = ResetPassword
    change_password = ChangePassword
    refresh_token = RefreshToken
