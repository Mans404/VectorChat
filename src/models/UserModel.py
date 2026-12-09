from sqlalchemy import update
from sqlalchemy.future import select
from sqlalchemy.exc import IntegrityError

from .BaseDataModel import BaseDataModel
from .db_schemes import User


class UserModel(BaseDataModel):
    """Users table access. Hashing and token work lives in utils/security.py."""

    def __init__(self, db_client: object):
        super().__init__(db_client=db_client)
        self.db_client = db_client

    @classmethod
    async def create_instance(cls, db_client: object):
        instance = cls(db_client)
        return instance

    async def create_user(self, email: str, password_hash: str, is_admin: bool = False):
        """Insert one user. Returns None when the email is already taken (unique constraint)."""
        user = User(user_email=email, user_password_hash=password_hash, is_admin=is_admin)
        try:
            async with self.db_client() as session:
                async with session.begin():
                    session.add(user)
                await session.commit()
                await session.refresh(user)
        except IntegrityError:
            return None
        return user

    async def get_user_by_email(self, email: str):
        async with self.db_client() as session:
            result = await session.execute(select(User).where(User.user_email == email))
            return result.scalar_one_or_none()

    async def get_user_by_id(self, user_id: int):
        async with self.db_client() as session:
            result = await session.execute(select(User).where(User.user_id == user_id))
            return result.scalar_one_or_none()

    async def list_users(self):
        """Every user, oldest first. Used by the admin listing."""
        async with self.db_client() as session:
            result = await session.execute(select(User).order_by(User.user_id))
            return result.scalars().all()

    async def set_admin(self, user_id: int, is_admin: bool = True) -> int:
        """Set or clear the admin flag. Returns the number of rows changed (0 when there is no such user)."""
        async with self.db_client() as session:
            async with session.begin():
                result = await session.execute(
                    update(User).where(User.user_id == user_id).values(is_admin=is_admin)
                )
        return result.rowcount or 0
