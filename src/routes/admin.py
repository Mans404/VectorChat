"""Admin-only routes: who exists, what projects exist, and which projects a user may use.

Every route here is behind require_admin, so a signed-in non-admin gets 403 admin_only.
The six project-scoped routes (upload, process, push, info, search, answer) are not here: they use
ensure_project_access, which lets admins through without an assignment.
"""
from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from models.ProjectModel import ProjectModel
from models.UserModel import UserModel
from models.UserProjectModel import UserProjectModel
from models.enums.ResponseEnums import ResponseSignal
from .dependencies import require_admin

admin_router = APIRouter(
    prefix="/api/v1/admin",
    tags=["api_v1", "admin"],
    dependencies=[Depends(require_admin)],
)


def _user_not_found() -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"signal": ResponseSignal.USER_NOT_FOUND.value},
    )


@admin_router.get("/users")
async def list_users(request: Request):
    """Every user, with the admin flag. No password hash leaves this endpoint."""
    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    users = await user_model.list_users()
    return JSONResponse(
        content={
            "signal": ResponseSignal.USERS_RETRIEVED.value,
            "total": len(users),
            "users": [
                {
                    "user_id": user.user_id,
                    "email": user.user_email,
                    "is_admin": bool(getattr(user, "is_admin", False)),
                    "created_at": user.created_at.isoformat() if getattr(user, "created_at", None) else None,
                }
                for user in users
            ],
        }
    )


@admin_router.get("/projects")
async def list_projects(request: Request, page: int = 1, page_size: int = 100):
    """Every project row, so there is a list of real project ids to assign from."""
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    projects, total_pages = await project_model.get_all_projects(page=page, page_size=page_size)
    return JSONResponse(
        content={
            "signal": ResponseSignal.PROJECTS_RETRIEVED.value,
            "page": page,
            "total_pages": total_pages,
            "projects": [
                {
                    "project_id": project.project_id,
                    "created_at": project.created_at.isoformat() if getattr(project, "created_at", None) else None,
                }
                for project in projects
            ],
        }
    )


@admin_router.get("/users/{user_id}/projects")
async def list_user_projects(request: Request, user_id: int):
    """The project ids one user may use. An admin shows an empty list: admins bypass the check."""
    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    user = await user_model.get_user_by_id(user_id)
    if user is None:
        return _user_not_found()

    access_model = await UserProjectModel.create_instance(db_client=request.app.db_client)
    project_ids = await access_model.list_projects_for_user(user_id=user_id)
    return JSONResponse(
        content={
            "signal": ResponseSignal.USER_PROJECTS_RETRIEVED.value,
            "user_id": user.user_id,
            "email": user.user_email,
            "is_admin": bool(getattr(user, "is_admin", False)),
            "total": len(project_ids),
            "projects": project_ids,
        }
    )


@admin_router.post("/users/{user_id}/projects/{project_id}", status_code=status.HTTP_201_CREATED)
async def assign_project(request: Request, user_id: int, project_id: int):
    """Give one user access to one project. Assigning twice answers 201 with already_assigned true."""
    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    user = await user_model.get_user_by_id(user_id)
    if user is None:
        return _user_not_found()

    access_model = await UserProjectModel.create_instance(db_client=request.app.db_client)
    created = await access_model.assign_project(user_id=user_id, project_id=project_id)

    # an assignment to an id nobody has uploaded to yet is allowed (useful before the first upload), but say so
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    project_exists = await project_model.get_project(project_id=project_id) is not None

    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={
            "signal": ResponseSignal.PROJECT_ASSIGNED.value,
            "user_id": user.user_id,
            "email": user.user_email,
            "project_id": project_id,
            "already_assigned": not created,
            "project_exists": project_exists,
        },
    )


@admin_router.delete("/users/{user_id}/projects/{project_id}")
async def revoke_project(request: Request, user_id: int, project_id: int):
    """Take one project away from one user. Answers 200 with revoked 0 when there was nothing to remove."""
    user_model = await UserModel.create_instance(db_client=request.app.db_client)
    user = await user_model.get_user_by_id(user_id)
    if user is None:
        return _user_not_found()

    access_model = await UserProjectModel.create_instance(db_client=request.app.db_client)
    revoked = await access_model.revoke_project(user_id=user_id, project_id=project_id)

    return JSONResponse(
        content={
            "signal": ResponseSignal.PROJECT_ASSIGNMENT_REMOVED.value,
            "user_id": user.user_id,
            "email": user.user_email,
            "project_id": project_id,
            "revoked": revoked,
        }
    )
