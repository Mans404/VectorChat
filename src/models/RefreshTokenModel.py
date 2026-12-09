from sqlalchemy import func, update
from sqlalchemy.future import select

from .BaseDataModel import BaseDataModel
from .db_schemes import RefreshToken


class RefreshTokenModel(BaseDataModel):
    """Refresh token rows. The token itself never reaches this layer, only its hash."""

    def __init__(self, db_client: object):
        super().__init__(db_client=db_client)
        self.db_client = db_client

    @classmethod
    async def create_instance(cls, db_client: object):
        instance = cls(db_client)
        return instance

    async def create_token(self, user_id: int, token_hash: str, expires_at):
        row = RefreshToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
        async with self.db_client() as session:
            async with session.begin():
                session.add(row)
            await session.commit()
            await session.refresh(row)
        return row

    async def get_by_hash(self, token_hash: str):
        async with self.db_client() as session:
            result = await session.execute(
                select(RefreshToken).where(RefreshToken.token_hash == token_hash)
            )
            return result.scalar_one_or_none()

    async def revoke_token(self, token_hash: str) -> int:
        """Revoke one token. Returns 1 when this call revoked it, 0 when it was unknown or already revoked."""
        async with self.db_client() as session:
            async with session.begin():
                result = await session.execute(
                    update(RefreshToken)
                    .where(RefreshToken.token_hash == token_hash, RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=func.now())
                )
        return result.rowcount or 0

    async def revoke_all_for_user(self, user_id: int) -> int:
        async with self.db_client() as session:
            async with session.begin():
                result = await session.execute(
                    update(RefreshToken)
                    .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=func.now())
                )
        return result.rowcount or 0
