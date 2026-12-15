"""Runtime configuration loader with lazy SSM Parameter Store lookup."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError


@dataclass(frozen=True)
class Settings:
    """Application settings resolved from environment variables."""

    aws_region: str
    places_table_name: str
    queries_table_name: str
    media_bucket_name: str
    gemini_model: str
    ssm_gemini_key_param: str
    ssm_webhook_secret_param: str
    ssm_whatsapp_token_param: str = "/tourism-guide/whatsapp-access-token"
    ssm_whatsapp_phone_id_param: str = "/tourism-guide/whatsapp-phone-id"
    ssm_telegram_token_param: str = "/tourism-guide/telegram-bot-token"


def load_settings() -> Settings:
    """Load settings from environment variables with safe defaults."""
    return Settings(
        aws_region=os.environ.get("AWS_REGION", "ap-south-1"),
        places_table_name=os.environ.get("TOURISM_PLACES_TABLE", "TourismPlaces"),
        queries_table_name=os.environ.get("TOURISM_QUERIES_TABLE", "TourismQueries"),
        media_bucket_name=os.environ.get("MEDIA_BUCKET_NAME", ""),
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-flash-latest"),
        ssm_gemini_key_param=os.environ.get("SSM_GEMINI_API_KEY_PARAM", "/tourism-guide/gemini-api-key"),
        ssm_webhook_secret_param=os.environ.get("SSM_WEBHOOK_SECRET_PARAM", "/tourism-guide/webhook-secret"),
        ssm_whatsapp_token_param=os.environ.get(
            "SSM_WHATSAPP_TOKEN_PARAM", "/tourism-guide/whatsapp-access-token"
        ),
        ssm_whatsapp_phone_id_param=os.environ.get(
            "SSM_WHATSAPP_PHONE_ID_PARAM", "/tourism-guide/whatsapp-phone-id"
        ),
        ssm_telegram_token_param=os.environ.get(
            "SSM_TELEGRAM_TOKEN_PARAM", "/tourism-guide/telegram-bot-token"
        ),
    )


@lru_cache(maxsize=8)
def get_ssm_parameter(param_name: str, region: str) -> str:
    """Fetch and cache a SecureString/String parameter from SSM Parameter Store."""
    if not param_name:
        return ""
    ssm = boto3.client("ssm", region_name=region)
    try:
        resp = ssm.get_parameter(Name=param_name, WithDecryption=True)
        return resp.get("Parameter", {}).get("Value", "")
    except ClientError:
        return ""


def get_gemini_api_key(settings: Settings) -> str:
    """Return Gemini API key from env override or SSM Parameter Store."""
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    return get_ssm_parameter(settings.ssm_gemini_key_param, settings.aws_region).strip()


def get_webhook_secret(settings: Settings) -> str:
    """Return webhook secret from env override or SSM Parameter Store."""
    env_secret = os.environ.get("WEBHOOK_SECRET", "").strip()
    if env_secret:
        return env_secret
    return get_ssm_parameter(settings.ssm_webhook_secret_param, settings.aws_region).strip()


def get_whatsapp_access_token(settings: Settings) -> str:
    """Return Meta WhatsApp Cloud API access token from env or SSM."""
    env_tok = os.environ.get("WHATSAPP_ACCESS_TOKEN", "").strip()
    if env_tok:
        return env_tok
    return get_ssm_parameter(settings.ssm_whatsapp_token_param, settings.aws_region).strip()


def get_whatsapp_phone_id(settings: Settings) -> str:
    """Return Meta WhatsApp Phone Number ID from env or SSM."""
    env_pid = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if env_pid:
        return env_pid
    return get_ssm_parameter(settings.ssm_whatsapp_phone_id_param, settings.aws_region).strip()


def get_telegram_bot_token(settings: Settings) -> str:
    """Return Telegram Bot API token from env or SSM."""
    env_tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if env_tok:
        return env_tok
    return get_ssm_parameter(settings.ssm_telegram_token_param, settings.aws_region).strip()
