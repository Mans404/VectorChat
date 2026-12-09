from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.future import select

from .BaseDataModel import BaseDataModel
from .db_schemes import UserProject


class UserProjectModel(BaseDataModel):
    """Which projects a user may use.

    The pair (user_id, project_id) is unique, so assigning twice is a no-op and revoking twice is harmless.
    """

    def __init__(self, db_client: object):
        super().__init__(db_client=db_client)
        self.db_client = db_client

    @classmethod
    async def create_instance(cls, db_client: object):
        instance = cls(db_client)
        return instance

    async def is_project_assigned(self, user_id: int, project_id: int) -> bool:
        async with self.db_client() as session:
            result = await session.execute(
                select(UserProject.user_project_id)
                .where(UserProject.user_id == user_id, UserProject.project_id == project_id)
                .limit(1)
            )
            return result.scalar_one_or_none() is not None

    async def assign_project(self, user_id: int, project_id: int) -> bool:
        """Give one user one project. True when this call created the row, False when it was already there."""
        row = UserProject(user_id=user_id, project_id=project_id)
        try:
            async with self.db_client() as session:
                async with session.begin():
                    session.add(row)
                await session.commit()
        except IntegrityError:
            return False
        return True

    async def revoke_project(self, user_id: int, project_id: int) -> int:
        """Take one project away. Returns the number of rows removed (0 when there was nothing to remove)."""
        async with self.db_client() as session:
            async with session.begin():
                result = await session.execute(
                    delete(UserProject).where(
                        UserProject.user_id == user_id,
                        UserProject.project_id == project_id,
                    )
                )
        return result.rowcount or 0

    async def list_projects_for_user(self, user_id: int):
        """The project ids this user is assigned, smallest first."""
        async with self.db_client() as session:
            result = await session.execute(
                select(UserProject.project_id)
                .where(UserProject.user_id == user_id)
                .order_by(UserProject.project_id)
            )
            return [row[0] for row in result.all()]

    async def list_user_ids_for_project(self, project_id: int):
        """The user ids assigned to one project."""
        async with self.db_client() as session:
            result = await session.execute(
                select(UserProject.user_id)
                .where(UserProject.project_id == project_id)
                .order_by(UserProject.user_id)
            )
            return [row[0] for row in result.all()]
