from .mini_rag_base import SqlAlchemyBase
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, func


class RefreshToken(SqlAlchemyBase):
    """One refresh token. Only the SHA-256 of the token is stored, never the token itself.

    A row is valid while revoked_at IS NULL and expires_at is in the future. Logout sets revoked_at.
    """

    __tablename__ = "refresh_tokens"

    refresh_token_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    issued_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
