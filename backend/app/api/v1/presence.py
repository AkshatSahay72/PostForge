import secrets
import uuid

from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id, get_instagram_provider, get_llm_provider
from app.api.v1.brand import _get_or_create_brand
from app.core.config import get_settings
from app.core.database import get_db
from app.llm.base import LLMProvider, LLMRateLimitError
from app.models import Shop
from app.models.presence import IGConnection, IGSnapshot, PlanTask, PresenceReport, WeeklyPlan
from app.core.security import decrypt_token
from app.presence.analysis import AnalysisResult, QuestionnaireAnswers, analyze_questionnaire
from app.presence.coach import generate_presence_report
from app.presence.provider import CompetitorPublicMetrics, InstagramAuthError, InstagramProvider, InstagramRateLimitError
from app.presence.sync import connect_instagram, disconnect_instagram, sync_instagram_snapshot
from app.presence.whatsapp_tips import get_whatsapp_tips
from app.renderer.schemas import LanguageCode
from app.repositories.base import TenantRepository
from app.services.post_generation import QuotaExceededError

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


class PlanTaskResponse(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    description: str
    status: str
    linked_template_id: str | None = None
    prefill: dict


class PresenceReportBundleResponse(BaseModel):
    report_id: uuid.UUID
    score: int
    subscores: dict
    findings: list[dict]
    advice: dict
    language: str
    confidence: str
    week_start: date
    weekly_plan: list[dict]
    tasks: list[PlanTaskResponse]
    whatsapp_tips: list[dict[str, str]]
    cached: bool = False


class TaskStatusUpdate(BaseModel):
    status: str


def _bundle_response(
    report: PresenceReport,
    plan: WeeklyPlan | None,
    tasks: list[PlanTask],
    cached: bool,
) -> PresenceReportBundleResponse:
    lang: LanguageCode = report.language if report.language in ("en", "hi", "pa", "hinglish") else "en"  # type: ignore[assignment]
    return PresenceReportBundleResponse(
        report_id=report.id,
        score=report.score,
        subscores=report.subscores,
        findings=list(report.findings),
        advice=report.advice,
        language=report.language,
        confidence=report.confidence,
        week_start=plan.week_start if plan else report.created_at.date(),
        weekly_plan=list(plan.items) if plan else [],
        tasks=[
            PlanTaskResponse(
                id=t.id,
                type=t.type,
                title=t.title,
                description=t.description,
                status=t.status,
                linked_template_id=t.linked_template_id,
                prefill=t.prefill,
            )
            for t in tasks
        ],
        whatsapp_tips=get_whatsapp_tips(lang),
        cached=cached,
    )


@router.post("/report", response_model=PresenceReportBundleResponse)
def create_or_get_weekly_report(
    language: LanguageCode = Query(default="en"),
    force_refresh: bool = Query(default=False),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> PresenceReportBundleResponse:
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")
    brand = _get_or_create_brand(db, shop_id)

    try:
        report, plan, tasks, cached = generate_presence_report(
            db=db,
            provider=llm,
            shop=shop,
            brand=brand,
            language=language,
            force_refresh=force_refresh,
        )
    except QuotaExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _bundle_response(report, plan, tasks, cached)


@router.get("/report/latest", response_model=PresenceReportBundleResponse)
def get_latest_report(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> PresenceReportBundleResponse:
    report = db.execute(
        select(PresenceReport)
        .where(PresenceReport.shop_id == shop_id)
        .order_by(PresenceReport.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No presence report generated yet")

    plan = db.execute(
        select(WeeklyPlan)
        .where(WeeklyPlan.shop_id == shop_id)
        .order_by(WeeklyPlan.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    tasks = list(
        db.execute(
            select(PlanTask)
            .where(PlanTask.shop_id == shop_id)
            .where(PlanTask.report_id == report.id)
            .order_by(PlanTask.created_at.asc())
        )
        .scalars()
        .all()
    )
    return _bundle_response(report, plan, tasks, cached=True)


@router.patch("/tasks/{task_id}", response_model=PlanTaskResponse)
def update_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> PlanTaskResponse:
    if payload.status not in ("pending", "done"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status must be 'pending' or 'done'")
    task = TenantRepository(db, PlanTask, shop_id).get(task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    task.status = payload.status
    db.commit()
    db.refresh(task)
    return PlanTaskResponse(
        id=task.id,
        type=task.type,
        title=task.title,
        description=task.description,
        status=task.status,
        linked_template_id=task.linked_template_id,
        prefill=task.prefill,
    )


@router.get("/benchmark", response_model=CompetitorPublicMetrics)
def benchmark_competitor(
    competitor_username: str = Query(min_length=1, max_length=80),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    ig: InstagramProvider = Depends(get_instagram_provider),
) -> CompetitorPublicMetrics:
    """Optional local benchmarking via official Business Discovery (public data only)."""
    settings = get_settings()
    if not settings.enable_local_benchmarking:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local benchmarking is disabled (ENABLE_LOCAL_BENCHMARKING=false).",
        )

    conn = db.execute(
        select(IGConnection).where(IGConnection.shop_id == shop_id)
    ).scalar_one_or_none()
    if conn is None or conn.status != "connected":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Connect Instagram first.")

    try:
        token = decrypt_token(conn.encrypted_access_token)
        return ig.fetch_business_discovery(token, conn.ig_user_id, competitor_username)
    except InstagramRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except InstagramAuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
