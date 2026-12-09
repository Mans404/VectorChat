"""What the signed-in user may open: their assigned project ids, or every project for an admin.

This is the one project listing a normal user is allowed to see. It answers only about the caller, so it
needs no admin flag; every other project route stays per-project and answers 404 for anything unassigned.
"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from models.ProjectModel import ProjectModel
from models.UserProjectModel import UserProjectModel
from models.enums.ResponseEnums import ResponseSignal
from .dependencies import get_current_user

me_router = APIRouter(
    prefix="/api/v1",
    tags=["api_v1", "me"],
)

# admins get every project, and there is no page parameter on this route, so walk the pages here
_PROJECT_PAGE_SIZE = 200


@me_router.get("/me/projects")
async def my_projects(request: Request, current_user=Depends(get_current_user)):
    """The project ids this user may use.

    An admin gets every project row, because an admin bypasses the per-project check. Everyone else gets
    exactly the ids an admin assigned to them, in the same shape as /api/v1/admin/users/{user_id}/projects.
    An id assigned before the project was ever uploaded to is listed too: it is the same list the admin sees.
    """
    is_admin = bool(getattr(current_user, "is_admin", False))
    project_ids = []

    if is_admin:
        project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
        page = 1
        while True:
            projects, total_pages = await project_model.get_all_projects(
                page=page, page_size=_PROJECT_PAGE_SIZE
            )
            project_ids.extend(project.project_id for project in projects)
            if not projects or page >= total_pages:
                break
            page += 1
    else:
        access_model = await UserProjectModel.create_instance(db_client=request.app.db_client)
        project_ids = await access_model.list_projects_for_user(user_id=current_user.user_id)

    return JSONResponse(
        content={
            "signal": ResponseSignal.USER_PROJECTS_RETRIEVED.value,
            "user_id": current_user.user_id,
            "email": current_user.user_email,
            "is_admin": is_admin,
            "total": len(project_ids),
            "projects": project_ids,
        }
    )
