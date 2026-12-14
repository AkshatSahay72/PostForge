import secrets
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id, get_instagram_provider
from app.core.config import get_settings
from app.core.database import get_db
from app.models.presence import IGConnection, IGSnapshot
from app.presence.analysis import AnalysisResult, QuestionnaireAnswers, analyze_questionnaire
from app.presence.provider import InstagramAuthError, InstagramProvider, InstagramRateLimitError
from app.presence.sync import connect_instagram, disconnect_instagram, sync_instagram_snapshot
from app.repositories.base import TenantRepository

router = APIRouter(prefix="/presence", tags=["presence"])


class OAuthUrlResponse(BaseModel):
    auth_url: str
    state: str


class ConnectRequest(BaseModel):
    code: str


class ConnectionStatusResponse(BaseModel):
    connected: bool
    username: str = ""
    ig_user_id: str = ""
    status: str = "disconnected"


class SyncResponse(BaseModel):
    snapshot_id: uuid.UUID
    source: str
    media_count: int


@router.get("/connect/url", response_model=OAuthUrlResponse)
def get_connect_url(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    ig: InstagramProvider = Depends(get_instagram_provider),
) -> OAuthUrlResponse:
    state = f"{shop_id.hex[:8]}_{secrets.token_urlsafe(8)}"
    return OAuthUrlResponse(auth_url=ig.build_oauth_url(state), state=state)


@router.post("/connect", response_model=ConnectionStatusResponse)
def connect_account(
    payload: ConnectRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    ig: InstagramProvider = Depends(get_instagram_provider),
) -> ConnectionStatusResponse:
    try:
        conn = connect_instagram(db, shop_id, ig, payload.code)
    except InstagramAuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ConnectionStatusResponse(
        connected=(conn.status == "connected"),
        username=conn.username,
        ig_user_id=conn.ig_user_id,
        status=conn.status,
    )


@router.get("/connection", response_model=ConnectionStatusResponse)
def get_connection_status(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ConnectionStatusResponse:
    conn = db.execute(
        select(IGConnection).where(IGConnection.shop_id == shop_id)
    ).scalar_one_or_none()
    if conn is None or conn.status != "connected":
        return ConnectionStatusResponse(connected=False, status=conn.status if conn else "disconnected")
    return ConnectionStatusResponse(
        connected=True,
        username=conn.username,
        ig_user_id=conn.ig_user_id,
        status=conn.status,
    )


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_account(
    delete_snapshots: bool = Query(default=True),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> None:
    disconnect_instagram(db, shop_id, delete_snapshots=delete_snapshots)


@router.post("/sync", response_model=SyncResponse)
def sync_account(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    ig: InstagramProvider = Depends(get_instagram_provider),
) -> SyncResponse:
    try:
        snap = sync_instagram_snapshot(db, shop_id, ig)
    except InstagramAuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    return SyncResponse(
        snapshot_id=snap.id,
        source=snap.source,
        media_count=len(snap.metrics.get("media", [])),
    )


@router.post("/questionnaire", response_model=AnalysisResult)
def submit_questionnaire(
    payload: QuestionnaireAnswers,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> AnalysisResult:
    """Tap-based fallback when owner skips connecting Instagram OAuth."""
    analysis = analyze_questionnaire(payload)
    snap = IGSnapshot(
        shop_id=shop_id,
        source="questionnaire",
        metrics={"answers": payload.model_dump(), "analysis": analysis.model_dump()},
    )
    TenantRepository(db, IGSnapshot, shop_id).add(snap)
    db.commit()
    return analysis


@router.post("/insights-screenshot")
async def upload_insights_screenshot(
    file: UploadFile = File(...),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
) -> dict[str, str]:
    """Optional Insights screenshot path; skipped unless ENABLE_INSIGHTS_SCREENSHOT_OCR=true."""
    settings = get_settings()
    if not settings.enable_insights_screenshot_ocr:
        return {
            "status": "skipped",
            "message": "Insights screenshot reading is disabled; using official API or questionnaire.",
        }
    return {
        "status": "accepted",
        "message": f"Received screenshot for shop {shop_id}; OCR extraction queued.",
    }
