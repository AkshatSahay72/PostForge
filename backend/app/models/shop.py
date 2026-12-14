import uuid

from sqlalchemy import Boolean, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, TimestampMixin, new_uuid


class Shop(Base, TimestampMixin):
    """Tenant root representing a single shop."""

    __tablename__ = "shops"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    business_type: Mapped[str] = mapped_column(String(120), default="retail", nullable=False)
    what_we_sell: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    address: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    tagline: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    tone: Mapped[str] = mapped_column(String(80), default="friendly", nullable=False)
    languages: Mapped[list[str]] = mapped_column(JSONType, default=lambda: ["en"], nullable=False)
    daily_llm_quota: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    last_style_level: Mapped[str] = mapped_column(String(24), default="designed", nullable=False)
    last_text_amount: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
