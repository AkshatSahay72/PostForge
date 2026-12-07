import uuid
from typing import Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

ModelT = TypeVar("ModelT")


class TenantRepository(Generic[ModelT]):
    """Central repository enforcing shop_id scoping on every query."""

    def __init__(self, db: Session, model: type[ModelT], shop_id: uuid.UUID) -> None:
        self.db = db
        self.model = model
        self.shop_id = shop_id

    def _base_stmt(self):
        return select(self.model).where(self.model.shop_id == self.shop_id)  # type: ignore[attr-defined]

    def get(self, record_id: uuid.UUID) -> ModelT | None:
        stmt = self._base_stmt().where(self.model.id == record_id)  # type: ignore[attr-defined]
        return self.db.execute(stmt).scalar_one_or_none()

    def list(self, limit: int = 100, offset: int = 0) -> list[ModelT]:
        stmt = self._base_stmt().limit(limit).offset(offset)
        return list(self.db.execute(stmt).scalars().all())

    def add(self, instance: ModelT) -> ModelT:
        if getattr(instance, "shop_id", None) is None:
            setattr(instance, "shop_id", self.shop_id)
        elif getattr(instance, "shop_id") != self.shop_id:
            raise PermissionError("Cross-tenant write rejected")
        self.db.add(instance)
        return instance

    def delete(self, record_id: uuid.UUID) -> bool:
        obj = self.get(record_id)
        if obj is None:
            return False
        self.db.delete(obj)
        return True
