from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import audit
from app.core.deps import current_user, db_session
from app.core.security import create_access_token, verify_password
from app.db.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


def user_out(u: User) -> dict:
    return {"email": u.email, "full_name": u.full_name, "role": u.role}


@router.post("/login")
async def login(body: LoginIn, session: AsyncSession = Depends(db_session)) -> dict:
    user = (
        await session.execute(select(User).where(User.email == body.email.strip().lower()))
    ).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        audit.record(session, actor=body.email[:200], action="LOGIN_FAILED", entity_type="user")
        await session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    audit.record(session, actor=user.email, action="LOGIN", entity_type="user", entity_id=user.id)
    await session.commit()
    return {
        "access_token": create_access_token(user.email, user.role),
        "token_type": "bearer",
        "user": user_out(user),
    }


@router.get("/me")
async def me(user: User = Depends(current_user)) -> dict:
    return user_out(user)
