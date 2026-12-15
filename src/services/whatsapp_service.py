"""Meta WhatsApp Cloud API client using Python stdlib urllib."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"


class WhatsAppService:
    """Sends messages and downloads media via Meta's official WhatsApp Cloud API."""

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        timeout: int = 15,
    ) -> None:
        self.access_token = access_token
        self.phone_number_id = phone_number_id
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        """Return True if both access token and phone number ID are configured."""
        return bool(self.access_token and self.phone_number_id)

    def send_text_message(self, to_phone: str, text: str, phone_number_id: str | None = None) -> dict[str, Any]:
        """Send a WhatsApp text reply (automatically truncated to 4096 chars)."""
        pid = phone_number_id or self.phone_number_id
        if not self.access_token or not pid:
            raise RuntimeError("WhatsApp Cloud API credentials are not configured")

        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "text",
            "text": {"body": (text or "")[:4096]},
        }
        return self._post_json(f"{GRAPH_API_BASE}/{pid}/messages", payload)

    def send_audio_message(self, to_phone: str, audio_url: str, phone_number_id: str | None = None) -> dict[str, Any]:
        """Send a WhatsApp audio message using a public/presigned MP3 URL."""
        pid = phone_number_id or self.phone_number_id
        if not self.access_token or not pid:
            raise RuntimeError("WhatsApp Cloud API credentials are not configured")

        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "audio",
            "audio": {"link": audio_url},
        }
        return self._post_json(f"{GRAPH_API_BASE}/{pid}/messages", payload)

    def download_media(self, media_id: str) -> bytes:
        """Fetch media URL from Meta Graph API and download raw bytes."""
        if not self.access_token:
            raise RuntimeError("WhatsApp access token is not configured")

        meta_req = urllib.request.Request(
            f"{GRAPH_API_BASE}/{media_id}",
            headers={"Authorization": f"Bearer {self.access_token}"},
            method="GET",
        )
        with urllib.request.urlopen(meta_req, timeout=self.timeout) as resp:
            meta_info = json.loads(resp.read().decode("utf-8"))

        media_url = meta_info.get("url")
        if not media_url:
            raise RuntimeError("Meta Graph API did not return a media download URL")

        dl_req = urllib.request.Request(
            media_url,
            headers={"Authorization": f"Bearer {self.access_token}"},
            method="GET",
        )
        with urllib.request.urlopen(dl_req, timeout=self.timeout) as resp:
            return resp.read()

    def _post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.access_token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"WhatsApp API HTTP {exc.code}: {body[:300]}") from exc
