import datetime as dt

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from helpers.config import get_settings, Settings
from models.RefreshTokenModel import RefreshTokenModel
from models.UserModel import UserModel
from models.enums.ResponseEnums import ResponseSignal
from .dependencies import get_current_user
from .schemes.auth import LoginRequest, RefreshRequest, RegisterRequest
from utils.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)

auth_router = APIRouter(
    prefix="/api/v1/auth",
    tags=["api_v1", "auth"],
)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


async def _issue_refresh_token(request: Request, user_id: int, app_settings: Settings):
    """Store a new refresh token (only its hash) and return the raw value."""
    token_model = await RefreshTokenModel.create_instance(db_client=request.app.db_client)
    raw_token = generate_refresh_token()
    expires_at = _now() + dt.timedelta(days=app_settings.REFRESH_TOKEN_EXPIRE_DAYS)
    await token_model.create_token(
        user_id=user_id,
        token_hash=hash_refresh_token(raw_token),
        expires_at=expires_at,
    )
    return raw_token


def _token_response(app_settings: Settings, user, refresh_token: str, signal: str) -> dict:
    return {
        "signal": signal,
        "access_token": create_access_token(user_id=user.user_id, email=user.user_email),
        "token_type": "bearer",
        "expires_in": app_settings.JWT_EXPIRE_MINUTES * 60,
        "refresh_token": refresh_token,
        "refresh_expires_in": app_settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    }


def _invalid_refresh_token() -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"signal": ResponseSignal.INVALID_REFRESH_TOKEN.value},
    )


@auth_router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(request: Request, payload: RegisterRequest):
    """Create one user. The password is hashed with bcrypt; the hash is never returned."""
    user_model = await UserModel.create_instance(db_client=request.app.db_client)

    if await user_model.get_user_by_email(payload.email) is not None:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"signal": ResponseSignal.EMAIL_ALREADY_REGISTERED.value},
        )

    user = await user_model.create_user(email=payload.email, password_hash=hash_password(payload.password))
    if user is None:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"signal": ResponseSignal.EMAIL_ALREADY_REGISTERED.value},
        )

    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={
            "signal": ResponseSignal.USER_REGISTERED.value,
            "user_id": user.user_id,
            "email": user.user_email,
        },
    )


@auth_router.post("/login")
async def login(request: Request, payload: LoginRequest, app_settings: Settings = Depends(get_settings)):
    """Exchange email and password for an access token and a refresh token."""
    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    user = await user_model.get_user_by_email(payload.email)

    # same answer for "no such user" and "wrong password", so the endpoint does not confirm which emails exist
    if user is None or not verify_password(payload.password, user.user_password_hash):
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"signal": ResponseSignal.INVALID_CREDENTIALS.value},
        )

    refresh_token = await _issue_refresh_token(request, user.user_id, app_settings)
    return JSONResponse(
        content=_token_response(app_settings, user, refresh_token, ResponseSignal.LOGIN_SUCCESS.value)
    )


@auth_router.post("/refresh")
async def refresh(request: Request, payload: RefreshRequest, app_settings: Settings = Depends(get_settings)):
    """Exchange a refresh token for a new access token.

    The refresh token is rotated: the one presented is revoked and a new one comes back, so a leaked token is
    only usable until the next refresh. A revoked, expired or unknown token answers 401.
    """
    token_model = await RefreshTokenModel.create_instance(db_client=request.app.db_client)
    token_hash = hash_refresh_token(payload.refresh_token)

    row = await token_model.get_by_hash(token_hash)
    if row is None or row.revoked_at is not None or row.expires_at <= _now():
        return _invalid_refresh_token()

    # revoke before issuing: two refreshes racing on the same token, the loser gets 401
    if not await token_model.revoke_token(token_hash):
        return _invalid_refresh_token()

    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    user = await user_model.get_user_by_id(row.user_id)
    if user is None:
        return _invalid_refresh_token()

    new_refresh_token = await _issue_refresh_token(request, user.user_id, app_settings)
    return JSONResponse(
        content=_token_response(app_settings, user, new_refresh_token, ResponseSignal.REFRESH_SUCCESS.value)
    )


@auth_router.post("/logout")
async def logout(request: Request, payload: RefreshRequest):
    """Revoke one refresh token so it can no longer be exchanged.

    An unknown or already revoked token still answers 200, so logout is idempotent and does not reveal whether
    a token existed. Access tokens are stateless and are not touched: one that is still inside its window keeps
    working until it expires.
    """
    token_model = await RefreshTokenModel.create_instance(db_client=request.app.db_client)
    revoked = await token_model.revoke_token(hash_refresh_token(payload.refresh_token))
    return JSONResponse(
        content={"signal": ResponseSignal.LOGGED_OUT.value, "revoked": revoked}
    )


@auth_router.post("/logout-all")
async def logout_all(request: Request, current_user=Depends(get_current_user)):
    """Revoke every refresh token of the signed-in user (all sessions). Needs a valid access token."""
    token_model = await RefreshTokenModel.create_instance(db_client=request.app.db_client)
    revoked = await token_model.revoke_all_for_user(current_user.user_id)
    return JSONResponse(
        content={"signal": ResponseSignal.LOGGED_OUT_ALL.value, "revoked": revoked}
    )
