import hmac
import uuid

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.llm.base import LLMProvider
from app.llm.groq_provider import GroqLLMProvider
from app.models import User
from app.presence.provider import InstagramProvider, MockInstagramProvider, OfficialInstagramProvider
from app.repositories.base import TenantRepository
from app.storage.r2 import LocalStorage, R2Storage

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate Bearer JWT and return the active User."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
        token_shop_id = uuid.UUID(payload["shop_id"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active or user.shop_id != token_shop_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or invalid",
        )
    return user


def get_current_shop_id(current_user: User = Depends(get_current_user)) -> uuid.UUID:
    """Central tenant dependency returning the authenticated user's shop_id."""
    return current_user.shop_id


def require_admin(
    x_admin_secret: str | None = Header(default=None, alias="X-Admin-Secret"),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> None:
    """Allow access either via X-Admin-Secret header or an authenticated admin user."""
    settings = get_settings()
    if x_admin_secret and hmac.compare_digest(x_admin_secret, settings.admin_api_key):
        return

    if credentials and credentials.credentials:
        user = get_current_user(credentials=credentials, db=db)
        if user.role == "admin":
            return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Admin privileges required",
    )


def _has_real_r2_config(settings) -> bool:
    return bool(
        settings.r2_endpoint_url
        and settings.r2_access_key_id
        and settings.r2_secret_access_key
        and "<account_id>" not in settings.r2_endpoint_url
        and not settings.r2_access_key_id.startswith("your-r2-")
    )


def get_r2_storage() -> R2Storage | LocalStorage:
    settings = get_settings()
    if _has_real_r2_config(settings):
        return R2Storage(settings=settings)
    if settings.app_env == "development":
        return LocalStorage()
    return R2Storage(settings=settings)


def get_llm_provider() -> LLMProvider:
    return GroqLLMProvider(settings=get_settings())


def get_instagram_provider() -> InstagramProvider:
    settings = get_settings()
    if settings.use_mock_instagram or not (
        settings.instagram_app_id and settings.instagram_app_secret
    ):
        return MockInstagramProvider()
    return OfficialInstagramProvider(settings=settings)


def make_tenant_repo(db: Session, model: type, shop_id: uuid.UUID) -> TenantRepository:
    return TenantRepository(db=db, model=model, shop_id=shop_id)
