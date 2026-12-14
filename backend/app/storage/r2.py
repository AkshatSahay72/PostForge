import re
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import boto3
from botocore.config import Config as BotoConfig

from app.core.config import Settings, get_settings

StorageCategory = Literal["photos", "logos", "renders"]

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    """Strip directory parts and unsafe characters from a user-supplied filename."""
    base = PurePosixPath(filename.replace("\\", "/")).name
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned or "file"


def build_shop_object_key(
    shop_id: uuid.UUID,
    category: StorageCategory,
    filename: str,
) -> str:
    """Build a tenant-scoped R2 object key."""
    safe_name = sanitize_filename(filename)
    return f"shops/{shop_id}/{category}/{uuid.uuid4().hex}_{safe_name}"


class R2Storage:
    """S3-compatible Cloudflare R2 storage helper."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            if not (
                self.settings.r2_endpoint_url
                and self.settings.r2_access_key_id
                and self.settings.r2_secret_access_key
            ):
                raise RuntimeError(
                    "Cloudflare R2 credentials are not configured "
                    "(R2_ENDPOINT_URL, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY)."
                )
            self._client = boto3.client(
                "s3",
                endpoint_url=self.settings.r2_endpoint_url,
                aws_access_key_id=self.settings.r2_access_key_id,
                aws_secret_access_key=self.settings.r2_secret_access_key,
                region_name="auto",
                config=BotoConfig(signature_version="s3v4"),
            )
        return self._client

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.client.put_object(
            Bucket=self.settings.r2_bucket_name,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def download_bytes(self, key: str) -> bytes:
        response = self.client.get_object(
            Bucket=self.settings.r2_bucket_name,
            Key=key,
        )
        return response["Body"].read()

    def delete_object(self, key: str) -> None:
        self.client.delete_object(
            Bucket=self.settings.r2_bucket_name,
            Key=key,
        )

    def generate_presigned_url(self, key: str, expires_in: int = 3600) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.settings.r2_bucket_name, "Key": key},
            ExpiresIn=expires_in,
        )


class LocalStorage:
    """Development-only local filesystem fallback when R2 is not configured."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or Path(__file__).resolve().parents[2] / "tmp" / "storage").resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, key: str) -> Path:
        target = (self.base_dir / key).resolve()
        if self.base_dir not in target.parents and target != self.base_dir:
            raise ValueError("Invalid storage key")
        return target

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        target = self._resolve_key(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def download_bytes(self, key: str) -> bytes:
        target = self._resolve_key(key)
        if not target.exists():
            raise FileNotFoundError(key)
        return target.read_bytes()

    def delete_object(self, key: str) -> None:
        target = self._resolve_key(key)
        if target.exists():
            target.unlink()

    def generate_presigned_url(self, key: str, expires_in: int = 3600) -> str:
        return f"/api/v1/storage/{key}"
