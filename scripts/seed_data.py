#!/usr/bin/env python3
"""
Seed sample data for Feature Usage Analytics API.

Creates realistic event data with multiple features, plans, devices,
and timestamps distributed over multiple days.
"""
import asyncio
import argparse
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import db
from app.config import settings


# Realistic feature set for a SaaS product
FEATURES = [
    "sidebar_search",
    "export_pdf",
    "dashboard_open",
    "report_share",
    "chart_create",
    "filter_apply",
    "data_import",
    "notification_view",
    "settings_update",
    "team_invite",
    "comment_add",
    "file_upload"
]

PLANS = ["free", "pro", "enterprise"]
DEVICES = ["web", "mobile", "tablet"]

# User ID pool (simulating different users)
USER_ID_POOL = [f"user-{i:04d}" for i in range(1, 101)]  # 100 users


def generate_events(num_events: int, days: int) -> list[dict]:
    """
    Generate realistic event data.

    Args:
        num_events: Total number of events to generate
        days: Number of days to distribute events over

    Returns:
        List of event dictionaries
    """
    events = []
    now = datetime.now(timezone.utc)

    # Feature popularity weights (some features used more than others)
    feature_weights = {
        "sidebar_search": 20,
        "dashboard_open": 18,
        "filter_apply": 15,
        "chart_create": 10,
        "export_pdf": 8,
        "report_share": 7,
        "notification_view": 6,
        "data_import": 5,
        "comment_add": 4,
        "file_upload": 3,
        "settings_update": 2,
        "team_invite": 2
    }

    # Plan distribution (realistic user distribution)
    plan_weights = {"free": 60, "pro": 30, "enterprise": 10}

    # Device distribution
    device_weights = {"web": 60, "mobile": 30, "tablet": 10}

    for i in range(num_events):
        # Distribute events over time with some clustering
        # More events during business hours, less at night
        day_offset = random.randint(0, days - 1)
        hour = random.choices(
            range(24),
            weights=[2, 1, 1, 1, 1, 2, 5, 8, 10, 10, 9, 8, 7, 8, 9, 8, 7, 6, 5, 4, 3, 2, 2, 2]
        )[0]
        minute = random.randint(0, 59)
        second = random.randint(0, 59)

        timestamp = now - timedelta(days=day_offset, hours=(23-hour), minutes=(59-minute), seconds=(59-second))

        # Select feature, plan, device based on weights
        feature = random.choices(list(feature_weights.keys()), weights=list(feature_weights.values()))[0]
        plan = random.choices(list(plan_weights.keys()), weights=list(plan_weights.values()))[0]
        device = random.choices(list(device_weights.keys()), weights=list(device_weights.values()))[0]

        # Select user (with some users being more active)
        user_id = random.choice(USER_ID_POOL)

        # Create event
        event = {
            "timestamp": timestamp.isoformat(),
            "user_id": user_id,
            "feature": feature,
            "plan": plan,
            "device": device,
            "metadata_json": f'{{"plan": "{plan}", "device": "{device}"}}'
        }

        events.append(event)

    # Sort by timestamp for realistic insertion order
    events.sort(key=lambda e: e["timestamp"])

    return events


async def insert_events_direct(events: list[dict]) -> int:
    """
    Insert events directly into database.

    Args:
        events: List of event dictionaries

    Returns:
        Number of events inserted
    """
    import hashlib

    # Hash user IDs
    processed_events = []
    received_at = datetime.now(timezone.utc).isoformat()

    for event in events:
        user_id_hash = hashlib.sha256(event["user_id"].encode()).hexdigest()
        processed_events.append((
            event["timestamp"],
            received_at,
            user_id_hash,
            event["feature"],
            event["plan"],
            event["device"],
            event["metadata_json"]
        ))

    query = """
        INSERT INTO events (
            timestamp, received_at, user_id_hash, feature, plan, device, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """

    await db.executemany(query, processed_events)

    return len(processed_events)


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Seed sample data for Feature Usage Analytics API"
    )
    parser.add_argument(
        "--num-events",
        type=int,
        default=1000,
        help="Number of events to generate (default: 1000)"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of days to distribute events over (default: 7)"
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed for reproducible data generation (optional)"
    )

    args = parser.parse_args()

    # Set random seed if provided
    if args.seed is not None:
        random.seed(args.seed)
        print(f"Using random seed: {args.seed}")

    print(f"Generating {args.num_events} events over {args.days} days...")
    events = generate_events(args.num_events, args.days)

    print(f"Connecting to database: {settings.DB_PATH}")
    await db.connect()

    try:
        print("Inserting events...")
        inserted = await insert_events_direct(events)

        print(f"\n✅ Successfully inserted {inserted} events")

        # Print summary statistics
        features_used = {}
        plans_used = {}
        devices_used = {}

        for event in events:
            features_used[event["feature"]] = features_used.get(event["feature"], 0) + 1
            plans_used[event["plan"]] = plans_used.get(event["plan"], 0) + 1
            devices_used[event["device"]] = devices_used.get(event["device"], 0) + 1

        print("\n📊 Summary:")
        print(f"  Time range: {events[0]['timestamp'][:19]} to {events[-1]['timestamp'][:19]} UTC")
        print(f"  Unique features: {len(features_used)}")
        print(f"  Plans: {', '.join(f'{k}={v}' for k, v in sorted(plans_used.items()))}")
        print(f"  Devices: {', '.join(f'{k}={v}' for k, v in sorted(devices_used.items()))}")

        print("\n  Top features:")
        for feature, count in sorted(features_used.items(), key=lambda x: x[1], reverse=True)[:5]:
            print(f"    {feature}: {count}")

        # Verify insertion
        result = await db.fetch_one("SELECT COUNT(*) as total FROM events")
        total = result["total"]
        print(f"\n  Total events in database: {total}")

    finally:
        await db.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
