"""Telegram Bot API client using Python stdlib urllib."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Any


class TelegramService:
    """Sends text/audio replies and downloads photos via the Telegram Bot API."""

    def __init__(self, bot_token: str, timeout: int = 15) -> None:
        self.bot_token = bot_token
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        """Return True when a Telegram bot token is present."""
        return bool(self.bot_token)

    def send_message(self, chat_id: int | str, text: str) -> dict[str, Any]:
        """Send a text message to a Telegram chat (4096-char limit)."""
        return self._post_json(
            "sendMessage",
            {"chat_id": chat_id, "text": (text or "")[:4096]},
        )

    def send_audio(self, chat_id: int | str, audio_url: str) -> dict[str, Any]:
        """Send an MP3 audio message using a presigned S3 URL."""
        return self._post_json(
            "sendAudio",
            {"chat_id": chat_id, "audio": audio_url},
        )

    def send_audio_bytes(
        self,
        chat_id: int | str,
        audio_bytes: bytes,
        filename: str = "tourism-guide.mp3",
    ) -> dict[str, Any]:
        """Upload raw MP3 bytes directly to Telegram sendAudio via multipart/form-data."""
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is not configured")

        boundary = f"----TgBoundary{uuid.uuid4().hex}"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="chat_id"\r\n\r\n'
            f"{chat_id}\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="audio"; filename="{filename}"\r\n'
            f"Content-Type: audio/mpeg\r\n\r\n"
        ).encode("utf-8") + audio_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

        url = f"https://api.telegram.org/bot{self.bot_token}/sendAudio"
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram API HTTP {exc.code}: {err_body[:300]}") from exc

    def download_file(self, file_id: str) -> bytes:
        """Resolve file_path via getFile and download the raw bytes."""
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is not configured")

        info = self._post_json("getFile", {"file_id": file_id})
        file_path = (info.get("result") or {}).get("file_path")
        if not file_path:
            raise RuntimeError("Telegram getFile did not return file_path")

        url = f"https://api.telegram.org/file/bot{self.bot_token}/{file_path}"
        with urllib.request.urlopen(url, timeout=self.timeout) as resp:
            return resp.read()

    def _post_json(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is not configured")

        url = f"https://api.telegram.org/bot{self.bot_token}/{method}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram API HTTP {exc.code}: {body[:300]}") from exc
