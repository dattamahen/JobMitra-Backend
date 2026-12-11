"""
Migration: migrate_email_preferences
Backfills email_preferences: { job_alerts: true } on all existing users
who don't have the field yet.

Safe to run multiple times — uses $exists: false filter, never overwrites.

Run once:
    python migrations/migrate_email_preferences.py
"""

import asyncio
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from db import db


async def run():
    await db.connect_to_mongo()
    collection = db.database["users"]

    result = await collection.update_many(
        {"email_preferences": {"$exists": False}},
        {"$set": {"email_preferences": {"job_alerts": True}}}
    )

    print(f"Backfilled email_preferences on {result.modified_count} user(s).")

    remaining = await collection.count_documents({"email_preferences": {"$exists": False}})
    print(f"Users still missing email_preferences: {remaining}  (expected: 0)")

    await db.close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(run())
