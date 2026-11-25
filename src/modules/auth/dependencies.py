"""FastAPI security dependencies for RBAC and JWT verification."""
from typing import Optional
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.security import decode_access_token
from src.database.session import get_db
from src.database.models import User
from src.modules.auth.service import AuthService
from src.core.exceptions import AuthenticationException, PermissionDeniedException

async def get_current_user(
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate bearer JWT token and return active user model."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yêu cầu xác thực Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_access_token(token, secret_key=settings.secret_key, algorithm=settings.algorithm)
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise AuthenticationException("Token payload missing subject identifier")
        user_id = int(user_id_str)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token không hợp lệ hoặc đã hết hạn: {str(exc)}",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await AuthService.get_by_id(db, user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại hoặc đã bị khóa",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user

async def require_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """Require user to have ADMIN role."""
    if current_user.role.upper() != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Truy cập bị từ chối: Yêu cầu quyền quản trị viên (ADMIN)",
        )
    return current_user

async def require_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Allow both ADMIN and normal USER."""
    return current_user
