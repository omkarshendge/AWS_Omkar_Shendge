"""Google Gemini REST API client for tourism Q&A, itineraries, and image reasoning."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

GEMINI_ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
)


class GeminiService:
    """Lightweight stdlib-only client for the Google Gemini generateContent API."""

    def __init__(self, api_key: str, model: str = "gemini-flash-latest", timeout: int = 25) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        """Return True if a Gemini API key is present."""
        return bool(self.api_key)

    def generate_travel_response(
        self,
        user_query: str,
        places_context: list[dict[str, Any]],
        language: str = "en",
    ) -> str:
        """Generate a concise WhatsApp-friendly tourism answer or itinerary."""
        if not self.is_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        context_json = json.dumps(places_context, ensure_ascii=False)
        prompt = (
            "You are a helpful, concise WhatsApp Local Tourism Guide assistant.\n"
            f"Respond in language code '{language}' (e.g., en=English, hi=Hindi, mr=Marathi).\n"
            "Use the provided database places when relevant, and include practical details "
            "(highlights, best time, entry fee, and Google Maps links using latitude/longitude if available).\n"
            "Keep formatting clean for WhatsApp (short paragraphs and bullet points).\n\n"
            f"Database Places Context:\n{context_json}\n\n"
            f"User Message:\n{user_query}"
        )
        return self._call_generate_content([{"text": prompt}])

    def identify_landmark_from_image(
        self,
        image_bytes: bytes,
        rekognition_labels: list[dict[str, Any]],
        places_context: list[dict[str, Any]],
        language: str = "en",
        mime_type: str = "image/jpeg",
    ) -> str:
        """Use Gemini Vision + Rekognition labels + DB context to identify a landmark."""
        if not self.is_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        labels_str = ", ".join(f"{l['name']} ({l['confidence']}%)" for l in rekognition_labels)
        context_json = json.dumps(places_context, ensure_ascii=False)
        prompt = (
            "You are a Local Tourism Guide assistant analyzing a tourist's photo.\n"
            f"Respond in language code '{language}'.\n"
            f"Amazon Rekognition detected labels: {labels_str or 'none'}.\n"
            f"Known places in database:\n{context_json}\n\n"
            "Identify the landmark or type of place shown, share interesting facts, best visiting time, "
            "and if it matches a known place in the database, include its details."
        )
        parts = [
            {"text": prompt},
            {
                "inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            },
        ]
        return self._call_generate_content(parts)

    def _call_generate_content(self, parts: list[dict[str, Any]]) -> str:
        """Execute HTTP POST against Gemini generateContent and extract text."""
        url = GEMINI_ENDPOINT_TMPL.format(model=self.model, api_key=self.api_key)
        payload = json.dumps(
            {
                "contents": [{"parts": parts}],
                "generationConfig": {
                    "maxOutputTokens": 600,
                    "thinkingConfig": {"thinkingBudget": 0},
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Gemini API HTTP {exc.code}: {body[:300]}") from exc

        candidates = data.get("candidates", [])
        if not candidates:
            return "Sorry, I could not generate a response right now."
        content_parts = candidates[0].get("content", {}).get("parts", [])
        texts = [p.get("text", "") for p in content_parts if p.get("text")]
        return "\n".join(texts).strip() or "Sorry, I could not generate a response right now."
