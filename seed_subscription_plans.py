"""
Run this once against any environment to seed subscription_plans collection.

Usage:
    APP_ENV=prod py seed_subscription_plans.py
    APP_ENV=dev  py seed_subscription_plans.py
    py seed_subscription_plans.py          # defaults to local
"""
import asyncio
import os
import sys
from datetime import datetime

# Load the correct .env file based on APP_ENV
app_env = os.getenv("APP_ENV", "local")
env_file = f".env.{app_env}"

from dotenv import load_dotenv
if os.path.exists(env_file):
    load_dotenv(env_file, override=True)
    print(f"Loaded {env_file}")
elif os.path.exists(".env"):
    load_dotenv(".env", override=True)
    print("Loaded .env (fallback)")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/jobmitra")
DB_NAME = MONGO_URI.split("/")[-1].split("?")[0]

print(f"ENV      : {app_env}")
print(f"DB       : {DB_NAME}")
print(f"MONGO_URI: {MONGO_URI[:40]}...")

FREE_PLAN = {
    "plan_id": "free_tier",
    "name": "Free Tier",
    "description": "Get started with limited credits",
    "amount": 0,
    "currency": "INR",
    "cv_downloads": 3,
    "mock_interviews": 2,
    "upi_id": None,
    "payment_link": "",
    "benefits": [
        "3 CV Downloads",
        "2 Mock Interviews",
        "Basic Job Search",
        "Resume Builder"
    ],
    "is_active": True,
    "is_default": True,
    "env": "all",
    "created_at": datetime.utcnow(),
    "updated_at": datetime.utcnow(),
}

PAID_PLAN = {
    "plan_id": "pro_149",
    "name": "Pro Plan",
    "description": "Unlock full access to all premium features",
    "amount": 149,
    "currency": "INR",
    "cv_downloads": 10,
    "mock_interviews": 10,
    "upi_id": "jobmouka@upi",
    "payment_link": "",   # <-- paste Razorpay payment link here if available
    "benefits": [
        "10 CV Downloads",
        "10 Mock Interviews",
        "Priority Support",
        "Access to Internal Job Market",
        "Refer & Hire Access"
    ],
    "is_active": True,
    "is_default": False,
    "env": app_env,
    "created_at": datetime.utcnow(),
    "updated_at": datetime.utcnow(),
}


async def seed():
    from motor.motor_asyncio import AsyncIOMotorClient
    client = AsyncIOMotorClient(MONGO_URI)
    col = client[DB_NAME]["subscription_plans"]

    for plan in [FREE_PLAN, PAID_PLAN]:
        existing = await col.find_one({"plan_id": plan["plan_id"]})
        if existing:
            await col.update_one(
                {"plan_id": plan["plan_id"]},
                {"$set": {**plan, "updated_at": datetime.utcnow()}}
            )
            print(f"Updated  : {plan['plan_id']}")
        else:
            await col.insert_one(plan)
            print(f"Inserted : {plan['plan_id']}")

    print("\n--- subscription_plans after seed ---")
    docs = await col.find({}, {"_id": 0, "plan_id": 1, "name": 1, "amount": 1, "env": 1, "is_default": 1, "payment_link": 1}).to_list(None)
    for d in docs:
        print(d)

    client.close()

asyncio.run(seed())
