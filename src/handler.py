"""AWS Lambda HTTP API v2 router for the Local Tourism Guide backend."""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from typing import Any

from src.config import (
    Settings,
    get_gemini_api_key,
    get_telegram_bot_token,
    get_webhook_secret,
    get_whatsapp_access_token,
    get_whatsapp_phone_id,
    load_settings,
)
from src.services.dynamo_service import DynamoService
from src.services.gemini_service import GeminiService
from src.services.polly_service import PollyService
from src.services.rekognition_service import RekognitionService
from src.services.s3_service import S3Service
from src.services.telegram_service import TelegramService
from src.services.whatsapp_service import WhatsAppService
from src.utils.response import error_response, json_response

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


@dataclass
class ServiceContainer:
    """Holds initialized service instances (injectable for unit testing)."""

    settings: Settings
    dynamo: DynamoService
    s3: S3Service
    rekognition: RekognitionService
    polly: PollyService
    gemini: GeminiService
    whatsapp: WhatsAppService | None = None
    telegram: TelegramService | None = None
    webhook_secret: str = ""


_CACHED_CONTAINER: ServiceContainer | None = None


def build_services() -> ServiceContainer:
    """Create and cache default AWS/Gemini service instances for Lambda warm starts."""
    global _CACHED_CONTAINER
    if _CACHED_CONTAINER is not None:
        return _CACHED_CONTAINER

    settings = load_settings()
    s3 = S3Service(bucket_name=settings.media_bucket_name, region=settings.aws_region)
    _CACHED_CONTAINER = ServiceContainer(
        settings=settings,
        dynamo=DynamoService(
            places_table_name=settings.places_table_name,
            queries_table_name=settings.queries_table_name,
            region=settings.aws_region,
        ),
        s3=s3,
        rekognition=RekognitionService(region=settings.aws_region),
        polly=PollyService(s3_service=s3, region=settings.aws_region),
        gemini=GeminiService(
            api_key=get_gemini_api_key(settings),
            model=settings.gemini_model,
        ),
        whatsapp=WhatsAppService(
            access_token=get_whatsapp_access_token(settings),
            phone_number_id=get_whatsapp_phone_id(settings),
        ),
        telegram=TelegramService(bot_token=get_telegram_bot_token(settings)),
        webhook_secret=get_webhook_secret(settings),
    )
    return _CACHED_CONTAINER


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    """Decode JSON request body from API Gateway HTTP API v2 event."""
    raw_body = event.get("body") or ""
    if not raw_body:
        return {}
    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode("utf-8")
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object")
    return parsed


def _enrich_place(place: dict[str, Any], s3: S3Service) -> dict[str, Any]:
    """Attach optional presigned imageUrl and Google Maps link to a place item."""
    enriched = dict(place)
    image_key = enriched.get("imageKey")
    if image_key and s3.bucket_name:
        enriched["imageUrl"] = s3.generate_presigned_url(image_key)
    lat = enriched.get("latitude")
    lon = enriched.get("longitude")
    if lat is not None and lon is not None:
        enriched["mapsUrl"] = f"https://www.google.com/maps?q={lat},{lon}"
    return enriched


def _is_authorized(event: dict[str, Any], expected_secret: str) -> bool:
    """Validate x-webhook-secret header when a webhook secret is configured."""
    if not expected_secret:
        return True
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    return headers.get("x-webhook-secret", "") == expected_secret


def _handle_health(services: ServiceContainer) -> dict[str, Any]:
    return json_response(
        200,
        {
            "status": "ok",
            "region": services.settings.aws_region,
            "placesTable": services.settings.places_table_name,
            "queriesTable": services.settings.queries_table_name,
            "geminiConfigured": services.gemini.is_configured,
        },
    )


def _handle_list_places(event: dict[str, Any], services: ServiceContainer) -> dict[str, Any]:
    params = event.get("queryStringParameters") or {}
    city = params.get("city")
    category = params.get("category")
    places = services.dynamo.list_places(city=city, category=category)
    enriched = [_enrich_place(p, services.s3) for p in places]
    return json_response(200, {"count": len(enriched), "places": enriched})


def _handle_get_place(place_id: str, services: ServiceContainer) -> dict[str, Any]:
    place = services.dynamo.get_place(place_id)
    if not place:
        return error_response(404, f"Place '{place_id}' not found")
    return json_response(200, {"place": _enrich_place(place, services.s3)})


def _handle_chat(body: dict[str, Any], services: ServiceContainer) -> dict[str, Any]:
    message = str(body.get("message", "")).strip()
    if not message:
        return error_response(400, "Field 'message' is required")

    user_phone = str(body.get("userPhone", "anonymous")).strip() or "anonymous"
    language = str(body.get("language", "en")).strip() or "en"
    include_voice = bool(body.get("includeVoice", False))
    city = body.get("city")

    keywords = [w for w in message.replace(",", " ").split() if len(w) > 2]
    if city:
        keywords.append(str(city))
    matched = services.dynamo.search_places_by_keywords(keywords, limit=5)
    if not matched:
        matched = services.dynamo.list_places(city=city, limit=5)

    if services.gemini.is_configured:
        reply_text = services.gemini.generate_travel_response(
            user_query=message,
            places_context=matched,
            language=language,
        )
        ai_mode = "gemini"
    elif matched:
        names = ", ".join(p.get("placeName", p.get("placeId", "")) for p in matched)
        reply_text = (
            f"Found {len(matched)} place(s) in database: {names}. "
            "(Configure GEMINI_API_KEY in SSM to enable full AI itineraries.)"
        )
        ai_mode = "database_fallback"
    else:
        reply_text = (
            "No places are currently seeded in TourismPlaces and GEMINI_API_KEY is not configured yet."
        )
        ai_mode = "unconfigured"

    voice_data: dict[str, str] | None = None
    if include_voice:
        voice_data = services.polly.synthesize_to_s3(reply_text, language=language)

    enriched_places = [_enrich_place(p, services.s3) for p in matched]
    services.dynamo.log_query(
        user_phone=user_phone,
        query_type="chat",
        user_input=message,
        response_text=reply_text,
        language=language,
        matched_place_ids=[p.get("placeId", "") for p in matched if p.get("placeId")],
    )

    payload: dict[str, Any] = {
        "reply": reply_text,
        "language": language,
        "aiMode": ai_mode,
        "places": enriched_places,
    }
    if voice_data:
        payload["voice"] = voice_data
    return json_response(200, payload)


def _handle_image_identify(body: dict[str, Any], services: ServiceContainer) -> dict[str, Any]:
    image_b64 = body.get("imageBase64")
    s3_key = body.get("s3Key")
    if not image_b64 and not s3_key:
        return error_response(400, "Provide either 'imageBase64' or 's3Key'")

    user_phone = str(body.get("userPhone", "anonymous")).strip() or "anonymous"
    language = str(body.get("language", "en")).strip() or "en"
    include_voice = bool(body.get("includeVoice", False))
    ext = str(body.get("imageExtension", "jpg")).strip() or "jpg"

    image_bytes: bytes | None = None
    if image_b64:
        s3_key, image_bytes = services.s3.upload_base64_image(str(image_b64), extension=ext)

    labels = services.rekognition.detect_labels(
        s3_bucket=services.s3.bucket_name if s3_key and image_bytes is None else None,
        s3_key=s3_key if image_bytes is None else None,
        image_bytes=image_bytes,
    )
    label_names = [lbl["name"] for lbl in labels]
    matched = services.dynamo.search_places_by_keywords(label_names, limit=5)

    if services.gemini.is_configured and image_bytes is not None:
        reply_text = services.gemini.identify_landmark_from_image(
            image_bytes=image_bytes,
            rekognition_labels=labels,
            places_context=matched,
            language=language,
        )
    else:
        top_labels = ", ".join(label_names[:5]) or "none"
        reply_text = f"Detected visual labels: {top_labels}."
        if matched:
            reply_text += " Possible matching places: " + ", ".join(
                p.get("placeName", "") for p in matched
            )

    voice_data: dict[str, str] | None = None
    if include_voice:
        voice_data = services.polly.synthesize_to_s3(reply_text, language=language)

    services.dynamo.log_query(
        user_phone=user_phone,
        query_type="image",
        user_input=s3_key or "image",
        response_text=reply_text,
        language=language,
        matched_place_ids=[p.get("placeId", "") for p in matched if p.get("placeId")],
    )

    payload: dict[str, Any] = {
        "reply": reply_text,
        "s3Key": s3_key,
        "labels": labels,
        "places": [_enrich_place(p, services.s3) for p in matched],
    }
    if voice_data:
        payload["voice"] = voice_data
    return json_response(200, payload)


def _handle_voice(body: dict[str, Any], services: ServiceContainer) -> dict[str, Any]:
    text = str(body.get("text", "")).strip()
    if not text:
        return error_response(400, "Field 'text' is required")
    language = str(body.get("language", "en")).strip() or "en"
    voice_data = services.polly.synthesize_to_s3(text, language=language)
    return json_response(200, voice_data)


def _handle_whatsapp_verify(event: dict[str, Any], services: ServiceContainer) -> dict[str, Any]:
    """Handle Meta WhatsApp Cloud API GET webhook verification challenge."""
    params = event.get("queryStringParameters") or {}
    mode = params.get("hub.mode", "")
    token = params.get("hub.verify_token", "")
    challenge = params.get("hub.challenge", "")

    if mode == "subscribe" and services.webhook_secret and token == services.webhook_secret:
        return {
            "statusCode": 200,
            "headers": {"Content-Type": "text/plain"},
            "body": str(challenge),
        }
    return error_response(403, "Forbidden: invalid hub.verify_token")


def _handle_whatsapp_webhook(body: dict[str, Any], services: ServiceContainer) -> dict[str, Any]:
    """Handle incoming Meta WhatsApp Cloud API webhook notifications."""
    entries = body.get("entry") or []
    for entry in entries:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            phone_number_id = (value.get("metadata") or {}).get("phone_number_id")
            for msg in value.get("messages") or []:
                sender = str(msg.get("from", "")).strip()
                msg_type = msg.get("type", "")
                if not sender:
                    continue

                if msg_type == "text":
                    text_body = ((msg.get("text") or {}).get("body") or "").strip()
                    if not text_body:
                        continue
                    chat_resp = json.loads(
                        _handle_chat(
                            {"userPhone": sender, "message": text_body, "language": "en"},
                            services,
                        )["body"]
                    )
                    if services.whatsapp and services.whatsapp.is_configured:
                        services.whatsapp.send_text_message(
                            sender, chat_resp.get("reply", ""), phone_number_id=phone_number_id
                        )
                elif msg_type == "image" and services.whatsapp and services.whatsapp.is_configured:
                    media_id = (msg.get("image") or {}).get("id", "")
                    if not media_id:
                        continue
                    img_bytes = services.whatsapp.download_media(media_id)
                    img_b64 = base64.b64encode(img_bytes).decode("ascii")
                    img_resp = json.loads(
                        _handle_image_identify(
                            {"userPhone": sender, "imageBase64": img_b64, "language": "en"},
                            services,
                        )["body"]
                    )
                    services.whatsapp.send_text_message(
                        sender, img_resp.get("reply", ""), phone_number_id=phone_number_id
                    )

    return json_response(200, {"status": "ok"})


def _handle_telegram_webhook(
    event: dict[str, Any], body: dict[str, Any], services: ServiceContainer
) -> dict[str, Any]:
    """Handle incoming Telegram Bot API webhook updates (text and photo)."""
    if services.webhook_secret:
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        if headers.get("x-telegram-bot-api-secret-token", "") != services.webhook_secret:
            return error_response(401, "Unauthorized: invalid Telegram secret token")

    message = body.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    if not chat_id:
        return json_response(200, {"status": "ok"})

    text = str(message.get("text") or "").strip()
    photos = message.get("photo") or []

    if text.startswith("/start"):
        welcome = (
            "Welcome to Local Tourism Guide! Ask me for tourist places or itineraries "
            "(e.g., 'Suggest a 1-day historical trip in Pune'), or send a landmark photo."
        )
        if services.telegram and services.telegram.is_configured:
            services.telegram.send_message(chat_id, welcome)
        return json_response(200, {"status": "ok"})

    if text:
        chat_resp = json.loads(
            _handle_chat(
                {
                    "userPhone": f"tg:{chat_id}",
                    "message": text,
                    "language": "en",
                    "includeVoice": True,
                },
                services,
            )["body"]
        )
        if services.telegram and services.telegram.is_configured:
            services.telegram.send_message(chat_id, chat_resp.get("reply", ""))
            audio_key = (chat_resp.get("voice") or {}).get("audioKey")
            if audio_key:
                try:
                    audio_bytes = services.s3.get_bytes(audio_key)
                    services.telegram.send_audio_bytes(chat_id, audio_bytes)
                except Exception:
                    logger.exception("Failed to send Telegram audio for chat_id=%s", chat_id)
    elif photos and services.telegram and services.telegram.is_configured:
        largest_file_id = photos[-1].get("file_id", "")
        if largest_file_id:
            img_bytes = services.telegram.download_file(largest_file_id)
            img_b64 = base64.b64encode(img_bytes).decode("ascii")
            img_resp = json.loads(
                _handle_image_identify(
                    {"userPhone": f"tg:{chat_id}", "imageBase64": img_b64, "language": "en"},
                    services,
                )["body"]
            )
            services.telegram.send_message(chat_id, img_resp.get("reply", ""))

    return json_response(200, {"status": "ok"})


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    services: ServiceContainer | None = None,
) -> dict[str, Any]:
    """Main Lambda entrypoint for API Gateway HTTP API v2 events."""
    svc = services or build_services()
    http_info = (event.get("requestContext") or {}).get("http") or {}
    method = str(http_info.get("method", "GET")).upper()
    path = str(event.get("rawPath") or http_info.get("path") or "/")

    try:
        if method == "GET" and path == "/v1/health":
            return _handle_health(svc)

        if method == "GET" and path == "/v1/places":
            return _handle_list_places(event, svc)

        if method == "GET" and path.startswith("/v1/places/"):
            place_id = path.removeprefix("/v1/places/").strip("/")
            return _handle_get_place(place_id, svc)

        if method == "GET" and path == "/v1/whatsapp/webhook":
            return _handle_whatsapp_verify(event, svc)

        if method == "POST":
            body = _parse_body(event)
            if path == "/v1/whatsapp/webhook":
                return _handle_whatsapp_webhook(body, svc)
            if path == "/v1/telegram/webhook":
                return _handle_telegram_webhook(event, body, svc)

            if not _is_authorized(event, svc.webhook_secret):
                return error_response(401, "Unauthorized: invalid x-webhook-secret")

            if path == "/v1/chat":
                return _handle_chat(body, svc)
            if path == "/v1/image-identify":
                return _handle_image_identify(body, svc)
            if path == "/v1/voice":
                return _handle_voice(body, svc)

        return error_response(404, f"Route not found: {method} {path}")
    except json.JSONDecodeError:
        return error_response(400, "Invalid JSON request body")
    except ValueError as exc:
        return error_response(400, str(exc))
    except Exception as exc:  # pragma: no cover - safety net for Lambda runtime
        logger.exception("Unhandled error processing %s %s", method, path)
        return error_response(500, "Internal server error", str(exc))
