"""Auth dependency: validates the bearer token and resolves the current user.

Applied per route (see routes/data.py and routes/nlp.py). /api/v1/ (health/welcome) and the auth routes stay open.
"""
from typing import Optional

from fastapi import Depends, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from fastapi import HTTPException
from models.UserModel import UserModel
from models.UserProjectModel import UserProjectModel
from models.enums.ResponseEnums import ResponseSignal
from utils.security import decode_access_token

# auto_error=False so a missing header is reported by us, in the same JSON shape as the other failures
bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(signal: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=signal,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    """The authenticated user row. Raises 401 when the token is missing, invalid, expired or unknown."""
    if credentials is None or not credentials.credentials:
        raise _unauthorized("not_authenticated")

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise _unauthorized("invalid_or_expired_token")

    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        raise _unauthorized("invalid_token")

    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    user = await user_model.get_user_by_id(user_id)
    if user is None:
        raise _unauthorized("unknown_user")
    return user


async def require_admin(current_user=Depends(get_current_user)):
    """Admin-only gate for routes/admin.py. A signed-in non-admin gets 403 admin_only."""
    if not getattr(current_user, "is_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=ResponseSignal.ADMIN_ONLY.value,
        )
    return current_user


def project_not_found() -> JSONResponse:
    """The one answer for "no such project" and "not your project". Same status, same body."""
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"signal": ResponseSignal.PROJECT_NOT_FOUND.value},
    )


async def ensure_project_access(request: Request, project_id: int, current_user) -> Optional[JSONResponse]:
    """None when this user may use this project, otherwise the 404 the route should return.

    Admins bypass the check. Everyone else needs a row in user_projects. A project they are not assigned is
    answered exactly like a project that does not exist, so the API never reveals which projects exist.
    Call this before get_project_or_create_one: an unassigned call must not create the project row either.
    """
    if getattr(current_user, "is_admin", False):
        return None

    access_model = await UserProjectModel.create_instance(db_client=request.app.db_client)
    if await access_model.is_project_assigned(user_id=current_user.user_id, project_id=project_id):
        return None

    return project_not_found()
