"""FastAPI router for user authentication and profile."""
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.database.session import get_db
from src.database.models import User
from src.modules.auth.service import AuthService
from src.modules.auth.dependencies import get_current_user, require_admin

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

class LoginRequest(BaseModel):
    username: str = Field(..., description="Tên đăng nhập")
    password: str = Field(..., description="Mật khẩu")

class LoginResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    user: dict

@router.post("/login", response_model=LoginResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Authenticate with username & password, returns JWT token with role."""
    user = await AuthService.authenticate_user(db, req.username, req.password)
    return AuthService.generate_token(user)

@router.get("/me")
async def get_profile(current_user: User = Depends(get_current_user)):
    """Get active user profile and RBAC role."""
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "role": current_user.role,
        "is_active": current_user.is_active,
    }

@router.post("/seed_default", status_code=status.HTTP_200_OK)
async def seed_default_users(db: AsyncSession = Depends(get_db)):
    """Initialize default admin & user accounts if absent."""
    return await AuthService.seed_default_users(db)
