import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, new_uuid, utcnow


class BrandProfile(Base):
    """Brand identity, colors, fonts, and contact details for a shop."""

    __tablename__ = "brand_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    shop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shops.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    logo_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    primary_color: Mapped[str] = mapped_column(String(16), default="#1E3A8A", nullable=False)
    secondary_color: Mapped[str] = mapped_column(String(16), default="#F59E0B", nullable=False)
    accent_color: Mapped[str] = mapped_column(String(16), default="#10B981", nullable=False)
    on_primary: Mapped[str] = mapped_column(String(16), default="#FFFFFF", nullable=False)
    on_secondary: Mapped[str] = mapped_column(String(16), default="#111827", nullable=False)
    font_choice: Mapped[str] = mapped_column(String(80), default="NotoSans", nullable=False)
    languages: Mapped[list[str]] = mapped_column(JSONType, default=lambda: ["en"], nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    address: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    tagline: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    business_type: Mapped[str] = mapped_column(String(120), default="retail", nullable=False)
    what_we_sell: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    tone: Mapped[str] = mapped_column(String(80), default="friendly", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
