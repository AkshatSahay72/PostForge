import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, TimestampMixin, new_uuid


class ShopFact(Base, TimestampMixin):
    """Confirmed, suggested, or rejected facts about a shop (tenant-scoped)."""

    __tablename__ = "shop_facts"
    __table_args__ = (
        Index("ix_shop_facts_shop_status", "shop_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    shop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="general", nullable=False)
    source: Mapped[str] = mapped_column(
        String(32), default="owner_edit", nullable=False
    )  # onboarding | owner_edit | suggested_confirmed
    status: Mapped[str] = mapped_column(
        String(24), default="confirmed", nullable=False
    )  # confirmed | suggested | rejected


class ShopMemory(Base, TimestampMixin):
    """Rolling compact post-history summary per shop (no LLM needed)."""

    __tablename__ = "shop_memory"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    shop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    recent_topics: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    recent_products: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    last_hooks: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    last_openings: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    narrative_angles_used: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    last_post_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    facts_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at_ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
