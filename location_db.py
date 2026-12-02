"""Database operations for location data."""
import logging
from db import db

logger = logging.getLogger(__name__)

INDIA_LOCATIONS = [
    {"city": "Bengaluru", "state": "Karnataka", "tier": 1, "category": "established", "aliases": ["Bangalore"]},
    {"city": "Hyderabad", "state": "Telangana", "tier": 1, "category": "established", "aliases": []},
    {"city": "Pune", "state": "Maharashtra", "tier": 1, "category": "established", "aliases": []},
    {"city": "Chennai", "state": "Tamil Nadu", "tier": 1, "category": "established", "aliases": []},
    {"city": "Mumbai", "state": "Maharashtra", "tier": 1, "category": "established", "aliases": []},
    {"city": "Gurugram", "state": "Haryana", "tier": 1, "category": "established", "aliases": ["Gurgaon"]},
    {"city": "Noida", "state": "Uttar Pradesh", "tier": 1, "category": "established", "aliases": []},
    {"city": "New Delhi", "state": "Delhi", "tier": 1, "category": "established", "aliases": ["Delhi"]},
    {"city": "Faridabad", "state": "Haryana", "tier": 1, "category": "established", "aliases": []},
    {"city": "Ghaziabad", "state": "Uttar Pradesh", "tier": 1, "category": "established", "aliases": []},
    {"city": "Ahmedabad", "state": "Gujarat", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Kolkata", "state": "West Bengal", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Coimbatore", "state": "Tamil Nadu", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Kochi", "state": "Kerala", "tier": 2, "category": "emerging", "aliases": ["Cochin"]},
    {"city": "Jaipur", "state": "Rajasthan", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Chandigarh", "state": "Chandigarh", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Mohali", "state": "Punjab", "tier": 2, "category": "emerging", "aliases": ["SAS Nagar"]},
    {"city": "Indore", "state": "Madhya Pradesh", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Vadodara", "state": "Gujarat", "tier": 2, "category": "emerging", "aliases": ["Baroda"]},
    {"city": "Thiruvananthapuram", "state": "Kerala", "tier": 2, "category": "emerging", "aliases": ["Trivandrum"]},
    {"city": "Bhubaneswar", "state": "Odisha", "tier": 2, "category": "emerging", "aliases": []},
    {"city": "Visakhapatnam", "state": "Andhra Pradesh", "tier": 2, "category": "emerging", "aliases": ["Vizag"]},
    {"city": "Mysuru", "state": "Karnataka", "tier": 3, "category": "potential", "aliases": ["Mysore"]},
    {"city": "Nagpur", "state": "Maharashtra", "tier": 3, "category": "potential", "aliases": []},
    {"city": "Lucknow", "state": "Uttar Pradesh", "tier": 3, "category": "potential", "aliases": []},
    {"city": "Mangaluru", "state": "Karnataka", "tier": 3, "category": "potential", "aliases": ["Mangalore"]},
    {"city": "Surat", "state": "Gujarat", "tier": 3, "category": "potential", "aliases": []},
    {"city": "Nashik", "state": "Maharashtra", "tier": 3, "category": "potential", "aliases": []},
    {"city": "Tiruchirappalli", "state": "Tamil Nadu", "tier": 3, "category": "potential", "aliases": ["Trichy"]},
    {"city": "Vijayawada", "state": "Andhra Pradesh", "tier": 3, "category": "potential", "aliases": []},
    {"city": "Hubballi-Dharwad", "state": "Karnataka", "tier": 3, "category": "potential", "aliases": ["Hubli", "Dharwad"]},
    {"city": "Belagavi", "state": "Karnataka", "tier": 3, "category": "potential", "aliases": ["Belgaum"]},
    {"city": "Bhopal", "state": "Madhya Pradesh", "tier": 3, "category": "potential", "aliases": []},
    {"city": "Raipur", "state": "Chhattisgarh", "tier": 3, "category": "potential", "aliases": []},
]


class LocationDatabase:
    @property
    def _col(self):
        return db.database["locations"]

    async def seed(self) -> int:
        """Upsert all India locations. Idempotent — safe to call on every startup."""
        upserted = 0
        for loc in INDIA_LOCATIONS:
            result = await self._col.update_one(
                {"city": loc["city"], "country_code": "IN"},
                {"$set": {**loc, "country": "India", "country_code": "IN"}},
                upsert=True,
            )
            if result.upserted_id:
                upserted += 1
        logger.info("Location seed: %d new locations inserted", upserted)
        return upserted

    async def search(self, q: str, limit: int = 10) -> list[dict]:
        """
        Typeahead search — matches city name, state, or aliases (case-insensitive prefix).
        Returns results sorted by tier asc (tier-1 cities first).
        """
        if not q or len(q) < 1:
            # Return top tier-1 cities when query is empty
            cursor = self._col.find(
                {"country_code": "IN", "tier": 1},
                {"_id": 0, "city": 1, "state": 1, "tier": 1, "category": 1}
            ).sort("city", 1).limit(limit)
            return await cursor.to_list(length=limit)

        import re
        pattern = re.compile(re.escape(q.strip()), re.IGNORECASE)
        cursor = self._col.find(
            {
                "country_code": "IN",
                "$or": [
                    {"city": {"$regex": pattern}},
                    {"state": {"$regex": pattern}},
                    {"aliases": {"$elemMatch": {"$regex": pattern}}},
                ]
            },
            {"_id": 0, "city": 1, "state": 1, "tier": 1, "category": 1}
        ).sort("tier", 1).limit(limit)
        return await cursor.to_list(length=limit)


location_db = LocationDatabase()
