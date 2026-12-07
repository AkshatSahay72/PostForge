import re
import uuid
from pathlib import PurePosixPath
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
