from .mini_rag_base import SqlAlchemyBase
from sqlalchemy import Column, Integer, DateTime, ForeignKey, UniqueConstraint, func


class UserProject(SqlAlchemyBase):
    """One project a user is allowed to use.

    Access is a row here: no row for a (user_id, project_id) pair means that user gets the same answer as for a
    project that does not exist. Admins are not stored here at all, they bypass the check.

    project_id has no foreign key on purpose: a project row is only created on the first upload, and an admin may
    want to hand out a project id before anything has been uploaded to it.
    """

    __tablename__ = "user_projects"

    user_project_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "project_id", name="uq_user_projects_user_project"),
    )
