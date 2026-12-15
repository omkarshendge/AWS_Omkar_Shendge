"""Idempotent script to seed sample tourist places into the TourismPlaces DynamoDB table."""

from __future__ import annotations

import argparse
from decimal import Decimal

import boto3

SAMPLE_PLACES = [
    {
        "placeId": "PLACE001",
        "placeName": "Sinhagad Fort",
        "city": "Pune",
        "state": "Maharashtra",
        "category": "Historical Fort",
        "description": (
            "A historic hill fort near Pune, popular for trekking, scenic views, "
            "and its connection to Maratha history."
        ),
        "activities": {"Historical exploration", "Photography", "Sightseeing", "Trekking"},
        "bestTime": "October to February",
        "entryFee": "Check current entry charges",
        "imageKey": "places/sinhagad-fort.jpg",
        "latitude": Decimal("18.3663"),
        "longitude": Decimal("73.7559"),
    },
    {
        "placeId": "PLACE002",
        "placeName": "Shaniwar Wada",
        "city": "Pune",
        "state": "Maharashtra",
        "category": "Historical Palace",
        "description": (
            "18th-century fortification in the heart of Pune, once the seat of the "
            "Peshwas of the Maratha Empire."
        ),
        "activities": {"Heritage walk", "Photography", "Light and sound show"},
        "bestTime": "October to March",
        "entryFee": "INR 25 (Indian) / INR 300 (Foreign)",
        "imageKey": "places/shaniwar-wada.jpg",
        "latitude": Decimal("18.5195"),
        "longitude": Decimal("73.8553"),
    },
    {
        "placeId": "PLACE003",
        "placeName": "Aga Khan Palace",
        "city": "Pune",
        "state": "Maharashtra",
        "category": "Historical Monument",
        "description": (
            "Italian-arched palace built in 1892, famous as a memorial to Mahatma Gandhi "
            "and India's freedom movement."
        ),
        "activities": {"Museum visit", "Garden walk", "Photography"},
        "bestTime": "October to March",
        "entryFee": "INR 25 (Indian) / INR 300 (Foreign)",
        "imageKey": "places/aga-khan-palace.jpg",
        "latitude": Decimal("18.5525"),
        "longitude": Decimal("73.9015"),
    },
    {
        "placeId": "PLACE004",
        "placeName": "Dagdusheth Halwai Ganpati Temple",
        "city": "Pune",
        "state": "Maharashtra",
        "category": "Temple",
        "description": (
            "Renowned Ganesh temple in Pune known for its ornate architecture and vibrant "
            "Ganeshotsav celebrations."
        ),
        "activities": {"Darshan", "Cultural visit"},
        "bestTime": "Year-round (Morning or Evening Aarti)",
        "entryFee": "Free",
        "imageKey": "places/dagdusheth-temple.jpg",
        "latitude": Decimal("18.5164"),
        "longitude": Decimal("73.8561"),
    },
    {
        "placeId": "PLACE005",
        "placeName": "Karla Caves",
        "city": "Lonavala",
        "state": "Maharashtra",
        "category": "Ancient Caves",
        "description": (
            "Ancient Buddhist rock-cut caves near Lonavala featuring one of the largest "
            "chaitya prayer halls in India."
        ),
        "activities": {"Heritage exploration", "Hiking", "Photography"},
        "bestTime": "June to February",
        "entryFee": "INR 25 (Indian) / INR 300 (Foreign)",
        "imageKey": "places/karla-caves.jpg",
        "latitude": Decimal("18.7833"),
        "longitude": Decimal("73.4706"),
    },
]


def seed_places(profile: str, region: str, table_name: str, overwrite: bool) -> None:
    """Write sample items into TourismPlaces."""
    session = boto3.Session(profile_name=profile, region_name=region)
    table = session.resource("dynamodb").Table(table_name)

    for item in SAMPLE_PLACES:
        kwargs = {"Item": item}
        if not overwrite:
            kwargs["ConditionExpression"] = "attribute_not_exists(placeId)"
        try:
            table.put_item(**kwargs)
            print(f"[INSERTED] {item['placeId']} - {item['placeName']}")
        except session.client("dynamodb").exceptions.ConditionalCheckFailedException:
            print(f"[SKIPPED]  {item['placeId']} - already exists (use --overwrite to update)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed sample places into TourismPlaces")
    parser.add_argument("--profile", default="tourism-dev")
    parser.add_argument("--region", default="ap-south-1")
    parser.add_argument("--table", default="TourismPlaces")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    seed_places(args.profile, args.region, args.table, args.overwrite)


if __name__ == "__main__":
    main()
