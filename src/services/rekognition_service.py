"""Amazon Rekognition wrapper for image label detection."""

from __future__ import annotations

from typing import Any

import boto3


class RekognitionService:
    """Detects visual labels from S3 objects or raw image bytes."""

    def __init__(self, region: str = "ap-south-1", rekognition_client: Any = None) -> None:
        self._client = rekognition_client or boto3.client("rekognition", region_name=region)

    def detect_labels(
        self,
        *,
        s3_bucket: str | None = None,
        s3_key: str | None = None,
        image_bytes: bytes | None = None,
        max_labels: int = 12,
        min_confidence: float = 65.0,
    ) -> list[dict[str, Any]]:
        """Run Rekognition DetectLabels and return simplified label dicts."""
        if image_bytes is not None:
            image_arg: dict[str, Any] = {"Bytes": image_bytes}
        elif s3_bucket and s3_key:
            image_arg = {"S3Object": {"Bucket": s3_bucket, "Name": s3_key}}
        else:
            raise ValueError("Provide either image_bytes or (s3_bucket and s3_key)")

        resp = self._client.detect_labels(
            Image=image_arg,
            MaxLabels=max_labels,
            MinConfidence=min_confidence,
        )
        return [
            {
                "name": label.get("Name", ""),
                "confidence": round(float(label.get("Confidence", 0.0)), 2),
            }
            for label in resp.get("Labels", [])
            if label.get("Name")
        ]
