"""Amazon Polly wrapper for multilingual MP3 voice synthesis."""

from __future__ import annotations

import uuid
from typing import Any

import boto3

from src.services.s3_service import S3Service

# Polly voice mapping for supported Indian languages.
# Note: Polly does not have a native Marathi (mr-IN) voice, so 'mr' falls back to Aditi (hi-IN).
VOICE_MAP: dict[str, tuple[str, str]] = {
    "en": ("Aditi", "en-IN"),
    "en-in": ("Aditi", "en-IN"),
    "hi": ("Aditi", "hi-IN"),
    "hi-in": ("Aditi", "hi-IN"),
    "mr": ("Aditi", "hi-IN"),
    "mr-in": ("Aditi", "hi-IN"),
}


class PollyService:
    """Synthesizes speech via Amazon Polly and stores MP3 files in S3."""

    MAX_TEXT_CHARS = 2800

    def __init__(
        self,
        s3_service: S3Service,
        region: str = "ap-south-1",
        polly_client: Any = None,
    ) -> None:
        self._s3 = s3_service
        self._polly = polly_client or boto3.client("polly", region_name=region)

    @staticmethod
    def resolve_voice(language: str) -> tuple[str, str]:
        """Return (VoiceId, LanguageCode) for the requested language."""
        return VOICE_MAP.get((language or "en").strip().lower(), ("Aditi", "en-IN"))

    def synthesize_to_s3(
        self,
        text: str,
        language: str = "en",
        expires_in: int = 3600,
    ) -> dict[str, str]:
        """Convert text to MP3, store in S3 under audio/, and return key + presigned URL."""
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("Text for voice synthesis cannot be empty")

        voice_id, lang_code = self.resolve_voice(language)
        resp = self._polly.synthesize_speech(
            Text=clean_text[: self.MAX_TEXT_CHARS],
            OutputFormat="mp3",
            VoiceId=voice_id,
            LanguageCode=lang_code,
        )
        audio_stream = resp["AudioStream"]
        audio_bytes = audio_stream.read()

        key = f"audio/{uuid.uuid4().hex}.mp3"
        self._s3.upload_bytes(audio_bytes, key, content_type="audio/mpeg")
        url = self._s3.generate_presigned_url(key, expires_in=expires_in) or ""

        return {
            "audioKey": key,
            "audioUrl": url,
            "voiceId": voice_id,
            "languageCode": lang_code,
        }
