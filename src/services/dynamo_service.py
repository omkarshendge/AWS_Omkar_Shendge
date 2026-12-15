"""DynamoDB repository for TourismPlaces and TourismQueries."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3


def normalize_item(item: dict[str, Any]) -> dict[str, Any]:
    """Convert DynamoDB Decimal/set attributes to standard Python types."""
    normalized: dict[str, Any] = {}
    for key, value in item.items():
        if isinstance(value, Decimal):
            normalized[key] = int(value) if value % 1 == 0 else float(value)
        elif isinstance(value, set):
            normalized[key] = sorted(value)
        else:
            normalized[key] = value
    return normalized


class DynamoService:
    """Encapsulates read/write operations on TourismPlaces and TourismQueries."""

    def __init__(
        self,
        places_table_name: str,
        queries_table_name: str,
        region: str = "ap-south-1",
        dynamodb_resource: Any = None,
    ) -> None:
        self._ddb = dynamodb_resource or boto3.resource("dynamodb", region_name=region)
        self._places = self._ddb.Table(places_table_name)
        self._queries = self._ddb.Table(queries_table_name)

    def get_place(self, place_id: str) -> dict[str, Any] | None:
        """Fetch a single tourist place by placeId."""
        resp = self._places.get_item(Key={"placeId": place_id})
        item = resp.get("Item")
        return normalize_item(item) if item else None

    def list_places(
        self,
        city: str | None = None,
        category: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return places from TourismPlaces, optionally filtered by city/category."""
        items: list[dict[str, Any]] = []
        scan_kwargs: dict[str, Any] = {}

        while True:
            resp = self._places.scan(**scan_kwargs)
            for raw in resp.get("Items", []):
                place = normalize_item(raw)
                if city and place.get("city", "").lower() != city.strip().lower():
                    continue
                if category and category.strip().lower() not in place.get("category", "").lower():
                    continue
                items.append(place)
                if len(items) >= limit:
                    return items

            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key

        return items

    def search_places_by_keywords(self, keywords: list[str], limit: int = 5) -> list[dict[str, Any]]:
        """Score and rank TourismPlaces items matching any keyword."""
        cleaned = [kw.strip().lower() for kw in keywords if kw and kw.strip()]
        if not cleaned:
            return []

        all_places = self.list_places(limit=200)
        scored: list[tuple[int, dict[str, Any]]] = []
        for place in all_places:
            haystack = " ".join(
                [
                    str(place.get("placeName", "")),
                    str(place.get("city", "")),
                    str(place.get("state", "")),
                    str(place.get("category", "")),
                    str(place.get("description", "")),
                    " ".join(place.get("activities", []) or []),
                ]
            ).lower()
            score = sum(1 for kw in cleaned if kw in haystack)
            if score > 0:
                scored.append((score, place))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [place for _, place in scored[:limit]]

    def log_query(
        self,
        user_phone: str,
        query_type: str,
        user_input: str,
        response_text: str,
        language: str = "en",
        matched_place_ids: list[str] | None = None,
        ttl_days: int = 30,
    ) -> dict[str, Any]:
        """Persist a user interaction to TourismQueries with TTL."""
        now = datetime.now(timezone.utc)
        item = {
            "userPhone": user_phone or "anonymous",
            "createdAt": now.isoformat(),
            "queryType": query_type,
            "userInput": user_input[:2000],
            "responseText": response_text[:4000],
            "language": language,
            "matchedPlaceIds": matched_place_ids or [],
            "expiresAt": int(time.time()) + (ttl_days * 86400),
        }
        self._queries.put_item(Item=item)
        return item
