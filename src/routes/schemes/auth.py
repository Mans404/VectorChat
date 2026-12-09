import re

from pydantic import BaseModel, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

# bcrypt ignores everything past 72 bytes, so longer passwords are rejected instead of silently truncated
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 72


class Credentials(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        value = (value or "").strip().lower()
        if not EMAIL_RE.match(value):
            raise ValueError("a valid email address is required")
        return value

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        if not isinstance(value, str) or not (MIN_PASSWORD_LENGTH <= len(value) <= MAX_PASSWORD_LENGTH):
            raise ValueError(
                f"password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters"
            )
        return value


class RefreshRequest(BaseModel):
    refresh_token: str

    @field_validator("refresh_token")
    @classmethod
    def _check_token(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("refresh_token is required")
        return value.strip()


class RegisterRequest(Credentials):
    pass


class LoginRequest(Credentials):
    pass
