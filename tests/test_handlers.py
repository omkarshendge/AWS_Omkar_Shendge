"""Unit tests for the Local Tourism Guide Lambda handlers and services."""

from __future__ import annotations

import base64
import io
import json
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from src.config import Settings
from src.handler import ServiceContainer, lambda_handler
from src.services.dynamo_service import DynamoService
from src.services.gemini_service import GeminiService
from src.services.polly_service import PollyService
from src.services.rekognition_service import RekognitionService
from src.services.s3_service import S3Service
from src.services.telegram_service import TelegramService
from src.services.whatsapp_service import WhatsAppService


def _make_event(
    method: str,
    path: str,
    body: dict | None = None,
    query: dict | None = None,
    headers: dict | None = None,
) -> dict:
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method, "path": path}},
        "queryStringParameters": query,
        "headers": headers or {},
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
    }


def _build_mock_container(
    places: list[dict] | None = None,
    gemini_key: str = "test-gemini-key",
    webhook_secret: str = "secret-123",
) -> tuple[ServiceContainer, MagicMock, MagicMock]:
    places = places if places is not None else []
    places_table = MagicMock()
    places_table.scan.return_value = {"Items": places}
    places_table.get_item.side_effect = lambda Key: {
        "Item": next((p for p in places if p["placeId"] == Key["placeId"]), None)
    }

    queries_table = MagicMock()
    ddb_resource = MagicMock()
    ddb_resource.Table.side_effect = lambda name: (
        places_table if name == "TourismPlaces" else queries_table
    )

    s3_client = MagicMock()
    s3_client.generate_presigned_url.side_effect = (
        lambda op, Params, ExpiresIn: f"https://s3.example.com/{Params['Key']}"
    )
    s3_client.get_object.return_value = {"Body": io.BytesIO(b"fake-mp3-bytes")}

    rek_client = MagicMock()
    rek_client.detect_labels.return_value = {
        "Labels": [
            {"Name": "Fort", "Confidence": 95.4},
            {"Name": "Mountain", "Confidence": 89.1},
        ]
    }

    polly_client = MagicMock()
    polly_client.synthesize_speech.return_value = {"AudioStream": io.BytesIO(b"fake-mp3-bytes")}

    settings = Settings(
        aws_region="ap-south-1",
        places_table_name="TourismPlaces",
        queries_table_name="TourismQueries",
        media_bucket_name="tourism-guide-media-test",
        gemini_model="gemini-flash-latest",
        ssm_gemini_key_param="/tourism-guide/gemini-api-key",
        ssm_webhook_secret_param="/tourism-guide/webhook-secret",
    )

    s3_svc = S3Service(bucket_name=settings.media_bucket_name, s3_client=s3_client)
    gemini_svc = GeminiService(api_key=gemini_key, model=settings.gemini_model)
    gemini_svc.generate_travel_response = MagicMock(return_value="Visit Sinhagad Fort at sunrise!")
    gemini_svc.identify_landmark_from_image = MagicMock(
        return_value="This looks like Sinhagad Fort near Pune."
    )

    whatsapp_svc = WhatsAppService(access_token="meta-token", phone_number_id="123456")
    whatsapp_svc.send_text_message = MagicMock(return_value={"messages": [{"id": "wamid.1"}]})

    telegram_svc = TelegramService(bot_token="123:tg-token")
    telegram_svc.send_message = MagicMock(return_value={"ok": True})
    telegram_svc.send_audio = MagicMock(return_value={"ok": True})
    telegram_svc.send_audio_bytes = MagicMock(return_value={"ok": True})

    container = ServiceContainer(
        settings=settings,
        dynamo=DynamoService("TourismPlaces", "TourismQueries", dynamodb_resource=ddb_resource),
        s3=s3_svc,
        rekognition=RekognitionService(rekognition_client=rek_client),
        polly=PollyService(s3_service=s3_svc, polly_client=polly_client),
        gemini=gemini_svc,
        whatsapp=whatsapp_svc,
        telegram=telegram_svc,
        webhook_secret=webhook_secret,
    )
    return container, queries_table, s3_client


SAMPLE_PLACE = {
    "placeId": "PLACE001",
    "placeName": "Sinhagad Fort",
    "city": "Pune",
    "state": "Maharashtra",
    "category": "Historical Fort",
    "description": "Historic hill fort near Pune.",
    "activities": {"Trekking", "Photography"},
    "bestTime": "October to February",
    "entryFee": "INR 25",
    "imageKey": "places/sinhagad-fort.jpg",
    "latitude": Decimal("18.3663"),
    "longitude": Decimal("73.7559"),
}


class TestTourismHandlers(unittest.TestCase):
    """Unit tests for API Gateway HTTP API v2 Lambda routes."""

    def test_health_endpoint(self):
        container, _, _ = _build_mock_container()
        resp = lambda_handler(_make_event("GET", "/v1/health"), services=container)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["placesTable"], "TourismPlaces")
        self.assertTrue(body["geminiConfigured"])

    def test_list_places_empty_table(self):
        container, _, _ = _build_mock_container(places=[])
        resp = lambda_handler(_make_event("GET", "/v1/places"), services=container)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["places"], [])

    def test_list_and_get_places_with_enrichment(self):
        container, _, _ = _build_mock_container(places=[SAMPLE_PLACE])
        resp = lambda_handler(
            _make_event("GET", "/v1/places", query={"city": "Pune"}),
            services=container,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["count"], 1)
        place = body["places"][0]
        self.assertEqual(place["activities"], ["Photography", "Trekking"])
        self.assertEqual(place["latitude"], 18.3663)
        self.assertEqual(place["imageUrl"], "https://s3.example.com/places/sinhagad-fort.jpg")
        self.assertEqual(place["mapsUrl"], "https://www.google.com/maps?q=18.3663,73.7559")

        not_found = lambda_handler(_make_event("GET", "/v1/places/MISSING"), services=container)
        self.assertEqual(not_found["statusCode"], 404)

    def test_chat_requires_valid_webhook_secret(self):
        container, _, _ = _build_mock_container(places=[SAMPLE_PLACE], webhook_secret="secret-123")
        resp = lambda_handler(
            _make_event("POST", "/v1/chat", body={"message": "Places in Pune"}),
            services=container,
        )
        self.assertEqual(resp["statusCode"], 401)

    def test_chat_with_gemini_and_voice(self):
        container, queries_table, s3_client = _build_mock_container(places=[SAMPLE_PLACE])
        resp = lambda_handler(
            _make_event(
                "POST",
                "/v1/chat",
                body={
                    "message": "Suggest fort in Pune",
                    "userPhone": "+919999999999",
                    "language": "hi",
                    "includeVoice": True,
                },
                headers={"x-webhook-secret": "secret-123"},
            ),
            services=container,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["aiMode"], "gemini")
        self.assertEqual(body["reply"], "Visit Sinhagad Fort at sunrise!")
        self.assertEqual(body["voice"]["languageCode"], "hi-IN")
        self.assertTrue(body["voice"]["audioUrl"].startswith("https://s3.example.com/audio/"))
        queries_table.put_item.assert_called_once()
        s3_client.put_object.assert_called_once()

    def test_chat_fallback_when_gemini_and_db_unconfigured(self):
        container, _, _ = _build_mock_container(places=[], gemini_key="")
        resp = lambda_handler(
            _make_event(
                "POST",
                "/v1/chat",
                body={"message": "Suggest places"},
                headers={"x-webhook-secret": "secret-123"},
            ),
            services=container,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["aiMode"], "unconfigured")

    def test_image_identify_with_base64(self):
        container, queries_table, s3_client = _build_mock_container(places=[SAMPLE_PLACE])
        fake_img = base64.b64encode(b"fake-jpeg-data").decode("ascii")
        resp = lambda_handler(
            _make_event(
                "POST",
                "/v1/image-identify",
                body={"imageBase64": fake_img, "userPhone": "+919999999999"},
                headers={"x-webhook-secret": "secret-123"},
            ),
            services=container,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertTrue(body["s3Key"].startswith("uploads/"))
        self.assertEqual(len(body["labels"]), 2)
        self.assertEqual(body["places"][0]["placeId"], "PLACE001")
        s3_client.put_object.assert_called_once()
        queries_table.put_item.assert_called_once()

    def test_voice_endpoint_and_validation(self):
        container, _, _ = _build_mock_container()
        bad = lambda_handler(
            _make_event(
                "POST",
                "/v1/voice",
                body={"text": ""},
                headers={"x-webhook-secret": "secret-123"},
            ),
            services=container,
        )
        self.assertEqual(bad["statusCode"], 400)

        ok = lambda_handler(
            _make_event(
                "POST",
                "/v1/voice",
                body={"text": "Welcome to Pune", "language": "en"},
                headers={"x-webhook-secret": "secret-123"},
            ),
            services=container,
        )
        self.assertEqual(ok["statusCode"], 200)
        body = json.loads(ok["body"])
        self.assertEqual(body["voiceId"], "Aditi")
        self.assertEqual(body["languageCode"], "en-IN")

    def test_whatsapp_webhook_verify_and_text_message(self):
        container, queries_table, _ = _build_mock_container(places=[SAMPLE_PLACE])
        bad_verify = lambda_handler(
            _make_event(
                "GET",
                "/v1/whatsapp/webhook",
                query={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "999"},
            ),
            services=container,
        )
        self.assertEqual(bad_verify["statusCode"], 403)

        ok_verify = lambda_handler(
            _make_event(
                "GET",
                "/v1/whatsapp/webhook",
                query={"hub.mode": "subscribe", "hub.verify_token": "secret-123", "hub.challenge": "999"},
            ),
            services=container,
        )
        self.assertEqual(ok_verify["statusCode"], 200)
        self.assertEqual(ok_verify["body"], "999")

        incoming_payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "metadata": {"phone_number_id": "123456"},
                                "messages": [
                                    {"from": "919999999999", "type": "text", "text": {"body": "Pune fort"}}
                                ],
                            }
                        }
                    ]
                }
            ]
        }
        post_resp = lambda_handler(
            _make_event("POST", "/v1/whatsapp/webhook", body=incoming_payload),
            services=container,
        )
        self.assertEqual(post_resp["statusCode"], 200)
        container.whatsapp.send_text_message.assert_called_once_with(
            "919999999999", "Visit Sinhagad Fort at sunrise!", phone_number_id="123456"
        )
        queries_table.put_item.assert_called_once()

    def test_telegram_webhook_secret_and_text_with_audio(self):
        container, queries_table, _ = _build_mock_container(places=[SAMPLE_PLACE])
        unauth = lambda_handler(
            _make_event("POST", "/v1/telegram/webhook", body={"message": {"chat": {"id": 42}, "text": "hi"}}),
            services=container,
        )
        self.assertEqual(unauth["statusCode"], 401)

        ok = lambda_handler(
            _make_event(
                "POST",
                "/v1/telegram/webhook",
                body={"message": {"chat": {"id": 42}, "text": "Pune fort"}},
                headers={"X-Telegram-Bot-Api-Secret-Token": "secret-123"},
            ),
            services=container,
        )
        self.assertEqual(ok["statusCode"], 200)
        container.telegram.send_message.assert_called_once_with(42, "Visit Sinhagad Fort at sunrise!")
        container.telegram.send_audio_bytes.assert_called_once_with(42, b"fake-mp3-bytes")
        queries_table.put_item.assert_called_once()


if __name__ == "__main__":
    unittest.main()
