"""HTTP response formatting and DynamoDB JSON serialization helpers."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any


def _json_default(obj: Any) -> Any:
    """Convert DynamoDB types (Decimal, set) into JSON-serializable primitives."""
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, set):
        return sorted(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def json_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    """Build an API Gateway HTTP API v2 JSON response."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(body, default=_json_default, ensure_ascii=False),
    }


def error_response(status_code: int, message: str, detail: str | None = None) -> dict[str, Any]:
    """Build a consistent JSON error response."""
    payload: dict[str, Any] = {"error": message}
    if detail:
        payload["detail"] = detail
    return json_response(status_code, payload)
