"""Database models registry for SQLAlchemy and Alembic discovery."""

from app.models.user import User, UserSession

__all__ = ["User", "UserSession"]
