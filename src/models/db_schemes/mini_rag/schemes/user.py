from .mini_rag_base import SqlAlchemyBase
from sqlalchemy import Column, String, Integer, DateTime, Boolean, func
from sqlalchemy.orm import relationship


class User(SqlAlchemyBase):
    """One API user. The password is stored only as a hash (see utils/security.py)."""

    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, autoincrement=True)
    user_email = Column(String, unique=True, nullable=False, index=True)
    user_password_hash = Column(String, nullable=False)
    # admins bypass the per-user project check and are the only ones who can assign projects (see routes/admin.py)
    is_admin = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    projects = relationship("Project", back_populates="user")
