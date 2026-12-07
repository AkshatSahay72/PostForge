from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.schemas import AcceptInviteRequest, LoginRequest, TokenResponse, UserMeResponse
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models import InviteCode, Shop, User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user_id=user.id, shop_id=user.shop_id, role=user.role)
    return TokenResponse(access_token=token, shop_id=user.shop_id, role=user.role)


@router.post("/accept-invite", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def accept_invite(payload: AcceptInviteRequest, db: Session = Depends(get_db)) -> TokenResponse:
    invite = db.execute(
        select(InviteCode).where(InviteCode.code == payload.invite_code.strip())
    ).scalar_one_or_none()

    if invite is None or invite.used_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or used invite code")

    expires_at = invite.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invite code has expired")

    email = payload.email.strip().lower()
    if invite.email and invite.email.lower() != email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invite code is bound to another email")

    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        shop_id=invite.shop_id,
        email=email,
        password_hash=hash_password(payload.password),
        role="owner",
        is_active=True,
    )
    db.add(user)
    db.flush()

    invite.used_by_user_id = user.id
    invite.used_at = datetime.now(timezone.utc)
    db.commit()

    token = create_access_token(user_id=user.id, shop_id=user.shop_id, role=user.role)
    return TokenResponse(access_token=token, shop_id=user.shop_id, role=user.role)


@router.get("/me", response_model=UserMeResponse)
def me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserMeResponse:
    shop = db.get(Shop, current_user.shop_id)
    return UserMeResponse(
        id=current_user.id,
        shop_id=current_user.shop_id,
        email=current_user.email,
        role=current_user.role,
        shop_name=shop.name if shop else "",
    )
