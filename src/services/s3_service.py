"""Amazon S3 helper for media uploads and presigned URL generation."""

from __future__ import annotations

import base64
import uuid
from typing import Any

import boto3


class S3Service:
    """Manages media objects and presigned URLs in the project S3 bucket."""

    def __init__(
        self,
        bucket_name: str,
        region: str = "ap-south-1",
        s3_client: Any = None,
    ) -> None:
        self.bucket_name = bucket_name
        self._s3 = s3_client or boto3.client("s3", region_name=region)

    def upload_bytes(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload raw bytes to S3 and return the object key."""
        if not self.bucket_name:
            raise ValueError("MEDIA_BUCKET_NAME is not configured")
        self._s3.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def upload_base64_image(self, image_b64: str, extension: str = "jpg") -> tuple[str, bytes]:
        """Decode base64 image data, upload under uploads/, and return (key, bytes)."""
        raw = base64.b64decode(image_b64)
        ext = extension.lstrip(".").lower() or "jpg"
        key = f"uploads/{uuid.uuid4().hex}.{ext}"
        content_type = "image/png" if ext == "png" else "image/jpeg"
        self.upload_bytes(raw, key, content_type=content_type)
        return key, raw

    def generate_presigned_url(self, key: str, expires_in: int = 3600) -> str | None:
        """Generate a temporary GET presigned URL for an S3 object."""
        if not self.bucket_name or not key:
            return None
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket_name, "Key": key},
            ExpiresIn=expires_in,
        )

    def get_bytes(self, key: str) -> bytes:
        """Download raw bytes for an S3 object."""
        if not self.bucket_name or not key:
            raise ValueError("Bucket name and key are required")
        resp = self._s3.get_object(Bucket=self.bucket_name, Key=key)
        return resp["Body"].read()
