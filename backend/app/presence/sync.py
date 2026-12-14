import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import decrypt_token, encrypt_token
from app.models.presence import IGConnection, IGSnapshot
from app.presence.provider import InstagramAuthError, InstagramProvider
from app.repositories.base import TenantRepository


def connect_instagram(
    db: Session,
    shop_id: uuid.UUID,
    provider: InstagramProvider,
    code: str,
) -> IGConnection:
    """Exchange OAuth code and store Fernet-encrypted token scoped to shop_id."""
    bundle = provider.exchange_code(code)
    encrypted = encrypt_token(bundle.access_token)

    existing = db.execute(
        select(IGConnection).where(IGConnection.shop_id == shop_id)
    ).scalar_one_or_none()

    if existing is None:
        conn = IGConnection(
            shop_id=shop_id,
            encrypted_access_token=encrypted,
            ig_user_id=bundle.ig_user_id,
            username=bundle.username,
            expires_at=bundle.expires_at,
            status="connected",
        )
        TenantRepository(db, IGConnection, shop_id).add(conn)
    else:
        existing.encrypted_access_token = encrypted
        existing.ig_user_id = bundle.ig_user_id
        if bundle.username:
            existing.username = bundle.username
        existing.expires_at = bundle.expires_at
        existing.status = "connected"
        conn = existing

    db.commit()
    db.refresh(conn)
    return conn


def disconnect_instagram(
    db: Session,
    shop_id: uuid.UUID,
    *,
    delete_snapshots: bool = True,
) -> None:
    """Delete stored OAuth tokens (and optionally snapshots) for this shop."""
    db.execute(delete(IGConnection).where(IGConnection.shop_id == shop_id))
    if delete_snapshots:
        db.execute(delete(IGSnapshot).where(IGSnapshot.shop_id == shop_id))
    db.commit()


def refresh_expiring_token(
    db: Session,
    conn: IGConnection,
    provider: InstagramProvider,
    *,
    within_days: int = 10,
) -> IGConnection:
    """Refresh long-lived Instagram token if it expires within `within_days`."""
    expires_at = conn.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at - datetime.now(timezone.utc) > timedelta(days=within_days):
        return conn

    try:
        plaintext = decrypt_token(conn.encrypted_access_token)
        refreshed = provider.refresh_token(plaintext)
        conn.encrypted_access_token = encrypt_token(refreshed.access_token)
        conn.expires_at = refreshed.expires_at
        conn.status = "connected"
        db.commit()
        db.refresh(conn)
        return conn
    except InstagramAuthError:
        conn.status = "expired"
        db.commit()
        raise


def sync_instagram_snapshot(
    db: Session,
    shop_id: uuid.UUID,
    provider: InstagramProvider,
) -> IGSnapshot:
    """Fetch profile, ~30 media, and insights from InstagramProvider and store IGSnapshot."""
    conn = db.execute(
        select(IGConnection).where(IGConnection.shop_id == shop_id)
    ).scalar_one_or_none()
    if conn is None or conn.status != "connected":
        raise InstagramAuthError("Instagram account is not connected")

    conn = refresh_expiring_token(db, conn, provider)
    access_token = decrypt_token(conn.encrypted_access_token)
    payload = provider.fetch_snapshot(access_token, conn.ig_user_id)

    if payload.profile.username and payload.profile.username != conn.username:
        conn.username = payload.profile.username

    snapshot = IGSnapshot(
        shop_id=shop_id,
        source="instagram_api",
        metrics=payload.model_dump(mode="json"),
    )
    TenantRepository(db, IGSnapshot, shop_id).add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return snapshot
