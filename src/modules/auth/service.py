"""User authentication and user management service."""
from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.logging import get_logger
from src.core.security import hash_password, verify_password, create_access_token
from src.database.models import User
from src.core.exceptions import AuthenticationException

logger = get_logger("security")

class AuthService:
    """Handles user credential verification and role assignment."""

    @staticmethod
    async def get_by_username(db: AsyncSession, username: str) -> Optional[User]:
        stmt = select(User).where(User.username == username.strip())
        res = await db.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
        stmt = select(User).where(User.id == user_id)
        res = await db.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def create_user(
        db: AsyncSession,
        username: str,
        password: str,
        role: str = "USER",
        email: Optional[str] = None,
    ) -> User:
        role_upper = role.upper().strip()
        if role_upper not in ("ADMIN", "USER"):
            role_upper = "USER"
        
        hashed = hash_password(password)
        user = User(
            username=username.strip(),
            email=email.strip() if email else None,
            hashed_password=hashed,
            role=role_upper,
            is_active=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        logger.info("user_created", username=user.username, role=user.role)
        return user

    @staticmethod
    async def authenticate_user(
        db: AsyncSession,
        username: str,
        password: str,
    ) -> User:
        user = await AuthService.get_by_username(db, username)
        if not user or not user.is_active:
            logger.warning("auth_failed_user_not_found_or_inactive", username=username)
            raise AuthenticationException("Tên đăng nhập hoặc mật khẩu không chính xác")
        
        if not verify_password(password, user.hashed_password):
            logger.warning("auth_failed_invalid_password", username=username)
            raise AuthenticationException("Tên đăng nhập hoặc mật khẩu không chính xác")
        
        logger.info("user_authenticated_successfully", username=user.username, role=user.role)
        return user

    @staticmethod
    def generate_token(user: User) -> dict:
        expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
        token = create_access_token(
            data={"sub": str(user.id), "username": user.username, "role": user.role},
            secret_key=settings.secret_key,
            algorithm=settings.algorithm,
            expires_delta=expires_delta,
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": int(expires_delta.total_seconds()),
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "role": user.role,
            }
        }

    @staticmethod
    async def seed_default_users(db: AsyncSession) -> dict:
        """Seed default admin and user accounts if none exist."""
        created = []
        admin_user = await AuthService.get_by_username(db, "admin")
        if not admin_user:
            admin_user = await AuthService.create_user(
                db=db,
                username="admin",
                password="Admin@123456",
                role="ADMIN",
                email="admin@tradingwarning.local",
            )
            created.append("admin")

        normal_user = await AuthService.get_by_username(db, "user")
        if not normal_user:
            normal_user = await AuthService.create_user(
                db=db,
                username="user",
                password="User@123456",
                role="USER",
                email="trader@tradingwarning.local",
            )
            created.append("user")

        return {"created_users": created}
